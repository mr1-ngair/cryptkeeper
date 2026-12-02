---
inclusion: always
---

# GrimVault — Technical Reference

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
| `app.py` | `GrimVaultAPI` class — pywebview JS API, vault registry, guardian lifecycle, async task dispatch |
| `guardians.py` | `DynamicGuardian` — stateful escalation model, dialogue, symbol/particle payloads |
| `folder_skin.py` | `desktop.ini` and `attrib` management, `SHChangeNotify` |
| `watcher.py` | Background OS process polling Explorer windows; triggers overlay on vault open |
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

- All vault operations (`lock_folder`, `temp_unlock_folder`, `relock_folder`, `permanent_unlock_folder`) must run inside `GrimVaultAPI._api_executor` (a `ThreadPoolExecutor`) — never on the pywebview main thread.
- The `_dispatch_api_action` helper routes calls to either sync execution or the async task queue depending on `_async_api`.
- `poll_api_task` lets the front-end poll for completion with a task ID; it must return within milliseconds.
- Guardian LLM dialogue (when enabled) submits to `_DIALOGUE_EXECUTOR` with a 2-second timeout; a stale generation token prevents late results from updating a newer state.
- File availability is probed with `CreateFileW` exclusive-open before bulk encrypt/decrypt to surface busy-file errors early, avoiding partial rollbacks.

## pywebview / WebView2 Rules

- Always call `webview.start(gui="edgechromium", debug=False)` explicitly; do not rely on the default backend selection.
- The dashboard window must use `transparent=False, frameless=False`. The overlay window must use `transparent=False, frameless=True, background_color="#0b0d14"` — **never** `transparent=True` on the overlay. WebView2 transparency composition triggers an `AllowExternalDrop` deadlock that freezes the cursor.
- **Never call `window.evaluate_js(...)` from inside a JS API method** (i.e. from a worker thread or any path reachable during a pywebview JS call). Doing so deadlocks the WebView2 message pump on Windows. The only safe call site is an event callback such as `window.events.loaded`.
- **Never call `window.create_file_dialog(...)` from a worker thread.** It must be called directly from the pywebview-exposed API method on the WebView2 thread.
- Every exposed API method must return a plain JSON-serialisable `dict` directly — not a `Future`, not a custom object.
- Heavy operations (Fernet encrypt/decrypt, `icacls`) must be submitted to `_api_executor` and return a `{pending: True, task_id}` token; the front-end polls with `poll_api_task`.

## Overlay Lifecycle Rules

- **Duplicate prevention:** before spawning an overlay, `watcher.py` checks `overlay_locks/<hash>.lock` for a running PID. If the PID is active (`GetExitCodeProcess` returns `STILL_ACTIVE = 259`), the spawn is skipped. If the PID is stale (process gone), the lock file is deleted and the spawn proceeds.
- **Lock file ownership:** the overlay process (`app.py --overlay`) writes its own PID to `overlay_locks/<hash>.lock` on startup and removes it on `atexit` and `window.events.closed`.
- **TEMP_OPEN skip:** `watcher.py` never triggers an overlay for a vault whose status is `TEMP_OPEN` — the user is already browsing their files.
- **Initial state delivery:** `app.py` pushes the first guardian state + security question to the overlay window via `window.evaluate_js` inside the `window.events.loaded` callback. `overlay.js` reads `window.__grimvaultInitialState` and calls `window.__grimvaultReady()` to render the question on first paint, eliminating the "THE VAULT IS QUIET..." placeholder.
- **Close handling:** the overlay X button, the Escape key, and `window.events.closed` all call `api.close_overlay()` / `window.destroy()` and remove the lock file.
- The overlay lock directory is `overlay_locks/` adjacent to `app.py`. Each lock filename is the first 16 hex digits of `sha256(normalised_vault_path)`.

## Windows COM / Explorer Watcher Rules

- **Never run `win32com` (`Shell.Application`) in a thread inside `app.py`.** COM STA polling in the same process as WebView2 starves the Windows message loop and freezes the UI.
- `watcher.py` must run as an isolated OS process, launched from `app.py` dashboard mode via `subprocess.Popen([sys.executable, "watcher.py"], creationflags=subprocess.CREATE_NO_WINDOW)`.
- `app.py` must terminate the watcher process on `window.events.closed` and via `atexit.register`.
- Inside `watcher.py`, `pythoncom.CoInitialize()` must live inside a `try/finally` block so `CoUninitialize()` is always called on exit, even after an unhandled exception.
- The watcher must poll at `POLL_SECONDS = 1.0` intervals and cache `vault_registry.json` reads by `os.path.getmtime()` so it does not re-read the file on every tick.
- `vault.py`'s metadata cache (`_META_CACHE`, keyed by `(mtime_ns, file_size)`) means repeated `get_vault_info` calls within a poll cycle hit memory, not disk.
- Path comparison between Explorer window locations and vault registry entries always uses `os.path.normcase(os.path.abspath(path))` (via `vault.normalize_path`) to handle drive-letter case and trailing separator differences on Windows.
