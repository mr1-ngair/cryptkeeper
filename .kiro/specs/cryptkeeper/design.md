# CryptKeeper — Design

## Architecture Overview

```
main.py
  └─ app.main()
       ├─ Dashboard mode ──► pywebview window (ui/index.html)
       │                        └─ CryptKeeperAPI (js_api)
       └─ Overlay mode   ──► pywebview frameless window (ui/overlay.html)
                                └─ CryptKeeperAPI (overlay_mode=True)

CryptKeeperAPI
  ├─ vault.py          ← all crypto, ACL, metadata I/O
  ├─ guardians.py      ← escalation state machine
  ├─ folder_skin.py    ← desktop.ini + attrib + SHChangeNotify
  └─ watcher.py        ← background Explorer poll loop
```

The front-end (plain HTML/CSS/JS, no framework) calls Python methods on `CryptKeeperAPI` via pywebview's JS-API bridge. All blocking operations are dispatched through `_dispatch_api_action`, which either runs synchronously (for small ops) or submits to `_api_executor` and returns a `{pending: true, task_id}` token the front-end polls with `poll_api_task`.

## Component Design

### vault.py

**Metadata** is stored outside the vault folder at `vault_metadata/<sha256(normalised_path)>/vault_meta.json`. This prevents metadata from being encrypted along with the vault contents and survives a botched relock that encrypts the folder.

**Key derivation** (`derive_fernet_key`): `sha256(key_salt + "\0" + "\0".join(normalised_answers))` → truncated to 32 bytes → URL-safe base64. The resulting 44-byte string is a valid Fernet key.

**Encryption flow** (`_encrypt_plaintext_files`):
1. For each source file, write `cipher.encrypt(plaintext)` to a `.cktmp` temporary file.
2. Only after all temporaries are written: unlink originals, rename temporaries to `.crypt`.
3. On any error, reverse both phases in reverse order and re-write any removed originals from their cached plaintext.

**Decryption flow** (`_decrypt_encrypted_files`): same two-phase atomicity; `InvalidToken` is surfaced immediately without retrying.

**DPAPI key wrap**: `_dpapi_transform(key, protect=True)` calls `CryptProtectData` with flag `1` (`CRYPTPROTECT_UI_FORBIDDEN`) so no dialog can appear from a background thread. The encrypted blob is stored as base64 in `wrapped_relock_key`. On non-Windows, the key is kept in an in-process `_TEMP_KEYS` dict.

**Metadata cache** (`_META_CACHE`): keyed by normalised path; invalidated by `(mtime_ns, file_size)` comparison on each read. Prevents redundant disk reads during rapid UI polling.

**Busy-file probe** (`_check_files_available`): calls `CreateFileW` with `GENERIC_READ` and `FILE_SHARE_NONE` for each target file before bulk operations. Raises `PermissionError` on the first locked file so the caller can surface a "busy" state without touching any other file.

### guardians.py

`DynamicGuardian` is a pure state machine. It owns:

- `failed_attempts` — increments on every wrong answer.
- `stage` — `min(failed_attempts, 3)`, drives `ESCALATION` table lookup.
- `locked_until` — epoch timestamp; non-zero means cooldown is active.
- `mood` — string enum: `idle`, `suspicious`, `angry`, `lockdown`, `unlocked`.

The `state()` method returns a serialisable dict (no Python objects) so pywebview can pass it directly to the JS front-end via JSON serialisation.

The optional LLM dialogue path (`USE_LLM_DIALOGUE = False` by default) submits to a single-worker `_DIALOGUE_EXECUTOR`. A generation counter prevents stale futures from overwriting newer dialogue. The 2-second timeout and `max_retries=0` ensure the UI is never held waiting.

### folder_skin.py

`apply_folder_skin` writes two files atomically in a try/except with full rollback:

1. `README_LOCKED_BY_CRYPTKEEPER.txt` — human-readable lock notice.
2. `desktop.ini` (UTF-16 LE) with `IconResource=<absolute_ico_path>,0`.

After writing, `attrib +s` on the folder makes Explorer read `desktop.ini`; `attrib +h +s` on `desktop.ini` hides it. `SHChangeNotify(SHCNE_UPDATEITEM, ...)` forces an immediate Explorer refresh.

`remove_folder_skin` mirrors this in reverse: `-h -s` on `desktop.ini`, unlink both files, `-s` on the folder, then `SHChangeNotify`.

### watcher.py

A daemon thread polls the list of open Explorer windows every ~1 second (via Windows Shell API or title-bar heuristic fallback). It maintains a set of `seen_vaults` and a debounce table to avoid repeatedly spawning the overlay for the same vault within a 60-second window.

When a vault is detected as newly opened, the watcher spawns `python main.py --overlay <path>` as a detached subprocess. It never reads vault metadata or answers.

### CryptKeeperAPI (app.py)

**Task dispatch pattern**:
```python
def lock_folder(self, ...):
    return self._dispatch_api_action("lock_folder", self._lock_folder_sync, ...)

def _lock_folder_sync(self, ...):
    # actual work
```

`_dispatch_api_action` checks `self._async_api`; if true, it submits `_lock_folder_sync` to `_api_executor` and returns `{pending: True, task_id: ...}`. The JS side polls `poll_api_task(task_id)` until `done: True`.

**Guardian lifecycle**: each vault path has at most one `DynamicGuardian` in `self.guardians`. Switching to a different vault resets the previous guardian's escalation. The active vault path is tracked in `self.active_vault`.

**Window escalation**: at stage ≥ 2 the window is set `on_top = True`; at stage 3 it is maximised. Dropping back below stage 2 restores the original size and removes `on_top`.

**Registry reconciliation**: on every `get_folders()` call, the registry is re-read, cross-checked against `vault_metadata/`, and pruned of paths whose metadata has been deleted or whose status is `UNLOCKED`. Writes are atomic via `.json.tmp` rename.

## Data Flow: Vault Lock

```
select_folder()
  → folder picker → {selected, path, preview}

lock_folder(path, importance, questions, answers)
  → _api_executor → _lock_folder_sync()
      → vault.lock_folder()
          → _encrypt_plaintext_files()     # Fernet
          → _write_meta()                  # vault_meta.json
          → folder_skin.apply_folder_skin() # desktop.ini + attrib
          → _apply_folder_acl()            # icacls /deny
      → DynamicGuardian(importance).assign_importance()
      → _write_registry()
  ← {ok, guardian, folder, folders, activity}
```

## Data Flow: Temp Unlock

```
unlock_folder(path, answers)
  → _api_executor → _unlock_folder_sync()
      → vault.temp_unlock_folder()
          → verify_answers()               # hash compare
          → _remember_relock_key()         # DPAPI wrap
          → _remove_folder_acl()           # icacls /remove:d
          → _decrypt_encrypted_files()     # Fernet
          → folder_skin.remove_folder_skin()
          → _write_meta()                  # status = temp_unlocked
      → os.startfile(path)
  ← {success, guardian, folder, folders, activity}
```

## Security Boundaries

| Boundary | Enforcement |
|----------|-------------|
| File confidentiality | Fernet AES-128-CBC + HMAC-SHA256 |
| Read access | icacls deny (Windows); degrades gracefully |
| Key material in memory | DPAPI-wrapped blob; plaintext key discarded post-encrypt |
| Answer verification | `secrets.compare_digest` on SHA-256 hashes |
| Cross-mode isolation | `relock` and `permanent_unlock` reject `overlay_mode=True` |
| Metadata location | Outside vault folder; path is a SHA-256 hash of the folder path |

## File Naming Conventions

- Encrypted files: `<original_name>.crypt`
- Temporary files during encrypt/decrypt: `<name>.cktmp`
- Vault metadata: `vault_metadata/<sha256>/vault_meta.json`
- Vault registry: `vault_registry.json` (sibling of `app.py`)
