---
inclusion: always
---

# CryptKeeper — Technical Reference

## Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.11+, Windows |
| Desktop shell | pywebview (uses EdgeChromium/WinRT backend on Windows) |
| Cryptography | `cryptography.fernet.Fernet` (AES-128-CBC + HMAC-SHA256) |
| Key derivation | SHA-256 over concatenated normalised answers + a per-vault hex salt |
| ACL enforcement | `subprocess` call to `icacls` with `/deny` for the current user |
| Folder skin | `attrib +s +h` on `desktop.ini`, `SHChangeNotify` to refresh Explorer |
| Secure key wrap | Windows DPAPI (`CryptProtectData` / `CryptUnprotectData`) via `ctypes.WinDLL("crypt32")` |
| Busy-file detection | `kernel32.CreateFileW` exclusive-open probe before encrypting |
| Guardian dialogue (optional) | OpenAI-compatible Gemini API, disabled by default (`USE_LLM_DIALOGUE = False`) |
| Test framework | pytest + hypothesis |

## Key Files

| File | Responsibility |
|------|---------------|
| `vault.py` | All cryptographic operations: lock, temp-unlock, relock, permanent-unlock, ACL, metadata I/O, DPAPI key wrapping |
| `app.py` | `CryptKeeperAPI` class — pywebview JS API, vault registry, guardian lifecycle, async task dispatch |
| `guardians.py` | `DynamicGuardian` — stateful escalation model, dialogue, symbol/particle payloads |
| `folder_skin.py` | `desktop.ini` and `attrib` management, `SHChangeNotify` |
| `watcher.py` | Background thread polling Explorer windows; triggers overlay on vault open |
| `main.py` | Entry point; delegates to `app.main()` |
| `ui/index.html` | Dashboard SPA |
| `ui/overlay.html` | Overlay SPA |
| `ui/script.js` | Dashboard controller (API calls, guardian animation, sound) |
| `ui/overlay.js` | Overlay controller |
| `ui/symbols.js` | Halloween symbol sprite renderer |

## Metadata Layout

Vault metadata lives **outside the protected folder** at:

```
vault_metadata/<sha256(normalised_folder_path)>/vault_meta.json
```

Fields stored: `vault`, `status`, `importance`, `questions`, `answers` (salted SHA-256 hashes only), `key_salt`, `encrypted_files`, `acl_enforced`, optional `wrapped_relock_key` (DPAPI blob, base64).

The vault registry (`vault_registry.json` next to `app.py`) is a JSON array of absolute folder paths that survived the last startup reconciliation.

## Windows icacls + Fernet Locking

Locking applies two independent layers:

1. **Fernet** — every non-metadata file is encrypted to `<name>.crypt`; the key is derived from answers and discarded after encryption.
2. **icacls deny** — `icacls <folder> /deny <username>:(OI)(CI)(R,RX)` prevents read/execute on all folder contents. If icacls fails, the vault is still protected by Fernet; `acl_enforced: false` is recorded in metadata.

Unlocking removes the deny rule first, then decrypts. Relocking re-encrypts first, then re-applies the deny rule.

## Answer Hashing

Answers are normalised (`strip().casefold()`) before hashing. Each answer gets its own 16-byte hex salt stored alongside its SHA-256 hash. The Fernet key derives from `sha256(key_salt + "\0" + join("\0", normalised_answers))`, encoded as URL-safe base64.

## Non-Blocking Performance Rules

- All vault operations (`lock_folder`, `temp_unlock_folder`, `relock_folder`, `permanent_unlock_folder`) must run inside `CryptKeeperAPI._api_executor` (a `ThreadPoolExecutor`) — never on the pywebview main thread.
- The `_dispatch_api_action` helper routes calls to either sync execution or the async task queue depending on `_async_api`.
- `poll_api_task` lets the front-end poll for completion with a task ID; it must return within milliseconds.
- The watcher loop uses `threading.Thread(daemon=True)` and must never block the main window event loop.
- Guardian LLM dialogue (when enabled) submits to `_DIALOGUE_EXECUTOR` with a 2-second timeout; a stale generation token prevents late results from updating a newer state.
- File availability is probed with `CreateFileW` exclusive-open before bulk encrypt/decrypt to surface busy-file errors early, avoiding partial rollbacks.
