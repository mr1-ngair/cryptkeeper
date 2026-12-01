# CryptKeeper — Tasks

## Implemented Features

The following tasks track the implemented features of CryptKeeper. All items below are marked done.

---

### TASK-01 Two-Mode Startup
- [x] Parse `--overlay <path>` CLI flag in `app.main()`.
- [x] Launch dashboard window (`ui/index.html`, 1280×820) when no flag is present.
- [x] Launch overlay window (`ui/overlay.html`, 760×480, frameless, transparent, `on_top`) when flag is present.
- [x] Validate overlay target is a locked vault before creating the window; exit with an error message otherwise.
- [x] Compute window position (bottom-right of primary screen, 24 px from edge) for overlay mode.

### TASK-02 Vault Encryption (lock_folder)
- [x] Derive a Fernet key from concatenated normalised answers and a per-vault random salt.
- [x] Encrypt every non-metadata file to `<name>.crypt` using a two-phase atomic write (`.cktmp` → rename).
- [x] Write `vault_meta.json` with status, importance, questions, salted answer hashes, `key_salt`, and `encrypted_files` count.
- [x] Apply `icacls /deny` ACL; record `acl_enforced: false` if icacls fails.
- [x] Apply folder skin (write `desktop.ini`, `README_LOCKED_BY_CRYPTKEEPER.txt`, set `attrib +s`).
- [x] Roll back all changes atomically on any error.
- [x] Abort with a clear error if `.crypt` files already exist without matching metadata.

### TASK-03 Four Guardian Tiers
- [x] Define `PERSONAS` dict with tier-specific `name`, `color`, `icon`, `questions`, `cooldown`, and `attempt_limit`.
- [x] Validate question/answer counts against the tier before locking.
- [x] Require a master passphrase for CRITICAL vaults (appended as a fourth answer entry).
- [x] Return tier colour and icon name in every guardian state payload.

### TASK-04 Guardian Escalation State Machine
- [x] Track `failed_attempts`, `stage` (0–3), `locked_until`, and `mood` in `DynamicGuardian`.
- [x] Increment stage and apply `ESCALATION` table values (`scale`, `intensity`, `vignette_opacity`) on each wrong answer.
- [x] Set `mood = "lockdown"`, maximise window, and enforce minimum 60-second cooldown at stage 3.
- [x] Reset all escalation state on a correct answer.
- [x] Respect per-tier `cooldown` and `attempt_limit` in `on_wrong_answer`.

### TASK-05 Guardian Visual State Payload
- [x] Return serialisable `state()` dict from every guardian method: `name`, `color`, `icon`, `importance`, `mood`, `expression`, `symbol_effect`, `dialogue`, `step`, `total_steps`, `scale`, `intensity`, `vignette_opacity`, `failed_attempts`, `attempt_limit`, `cooldown_remaining`, `stage`.
- [x] Map mood to expression (`unlocked` → `smile`, `suspicious/angry` → `scare`, `lockdown` → `lockdown`, else `idle`).
- [x] Select symbol set and particle count from `IDLE_SYMBOLS` or `REACTION_SYMBOLS` based on expression.

### TASK-06 Optional LLM Dialogue
- [x] Gate LLM calls behind `USE_LLM_DIALOGUE = False` compile-time flag.
- [x] Submit dialogue generation to `_DIALOGUE_EXECUTOR` (single-worker thread pool) with 2-second timeout.
- [x] Use a generation counter to discard stale futures.
- [x] Fire a callback (`_dialogue_callback`) with the new text so the UI can update without polling.
- [x] Fall back to static taunt strings if the API is unavailable or returns an error.

### TASK-07 Temporary Unlock
- [x] Verify all answers with `secrets.compare_digest` before any file operation.
- [x] Wrap the Fernet key with DPAPI (`CryptProtectData`, flag `1`) and store as base64 `wrapped_relock_key` in metadata.
- [x] Remove ACL, decrypt files in-place, remove folder skin, update status to `temp_unlocked`.
- [x] Open the folder in Windows Explorer via `os.startfile`.
- [x] Restore ACL and re-encrypt if metadata write fails (full rollback).

### TASK-08 Manual Relock
- [x] Implement `relock_folder` to re-encrypt plaintext files, re-apply folder skin and ACL.
- [x] Return `{ok: False, busy: True}` when any file cannot be opened exclusively (Windows error 32/33).
- [x] Write `suppress_overlay_until_exit: True` into metadata after a manual dashboard relock to prevent the watcher from immediately re-triggering the overlay.

### TASK-09 Permanent Unlock
- [x] Handle both `LOCKED` and `TEMP_OPEN` vault states in `permanent_unlock_folder`.
- [x] Verify answers, remove ACL, decrypt if needed, remove folder skin, delete `vault_meta.json`.
- [x] Reject this operation in overlay mode.

### TASK-10 Folder Skin
- [x] Write `desktop.ini` (UTF-16 LE) with `IconResource=<absolute_ico_path>,0`.
- [x] Write `README_LOCKED_BY_CRYPTKEEPER.txt` with a human-readable lock notice.
- [x] Set `attrib +s` on the folder and `attrib +h +s` on `desktop.ini`.
- [x] Call `SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW)` to force an immediate Explorer refresh.
- [x] Provide full rollback in `apply_folder_skin` on any failure.
- [x] Provide `remove_folder_skin` with error accumulation (returns `list[str]`).
- [x] Validate that each tier's `.ico` file exists and is 256×256 before accepting it.

### TASK-11 Explorer Watcher
- [x] Poll open Explorer windows (and fall back to active window title) in a daemon background thread.
- [x] Match open paths against the list of LOCKED vault paths using prefix matching.
- [x] Debounce triggers: suppress re-triggering for 60 seconds after the first detection.
- [x] Respect `suppress_overlay_until_exit` metadata flag; call `clear_overlay_suppression` after the process exits.
- [x] Spawn `python main.py --overlay <path>` as a detached subprocess on match.

### TASK-12 Vault Registry
- [x] Load `vault_registry.json` on startup; create if missing.
- [x] Reconcile registry against `vault_metadata/` on every `get_folders()` call.
- [x] Write registry atomically via `.json.tmp` rename.
- [x] Handle missing or corrupt registry files gracefully (log warning, continue).

### TASK-13 Answer Privacy Enforcement
- [x] Normalise answers with `strip().casefold()` before hashing.
- [x] Use `secrets.compare_digest` for all hash comparisons.
- [x] Never include plaintext answers in log output, API responses, or metadata.
- [x] Clear `_TEMP_KEYS` entry for a vault after relock or permanent unlock.

### TASK-14 Async API Dispatch
- [x] Implement `_dispatch_api_action` routing to sync or async execution based on `_async_api` flag.
- [x] Return `{pending: True, task_id}` for async calls.
- [x] Implement `poll_api_task(task_id)` returning `{done, result}` or `{done: False}`.
- [x] Expire task entries from `_api_tasks` after result is retrieved.

### TASK-15 Busy-File Probe
- [x] Implement `_check_files_available` using `CreateFileW` with exclusive open on each target file.
- [x] Call before bulk encrypt and before bulk decrypt.
- [x] Raise `PermissionError` on the first locked file so callers can return a `busy: True` response without touching other files.

### TASK-16 Metadata Caching
- [x] Cache `vault_meta.json` reads in `_META_CACHE` keyed by normalised path.
- [x] Invalidate cache entries by `(mtime_ns, file_size)` comparison.
- [x] Update cache on every `_write_meta` call.
- [x] Cache `vault_metadata/` directory listing in `_VAULT_PATHS_CACHE` keyed by directory `mtime_ns`.

### TASK-17 Test Suite
- [x] Hypothesis property test: `lock → unlock` round-trip preserves all bytes for arbitrary binary content.
- [x] Hypothesis property test: wrong answer never unlocks for arbitrary payload and answer strings.
- [x] Unit tests for guardian escalation: stage, scale, mood, expression, intensity, vignette.
- [x] Unit test: correct answer resets escalation and returns `expression = "smile"`.
- [x] Unit tests for watcher: prefix matching, title-bar fallback, debounce logic.
- [x] Integration test: `lock_folder` → `unlock_folder` → sidebar update via `CryptKeeperAPI`.
- [x] Integration test: re-registering an already-locked vault does not re-encrypt.
- [x] Unit test: each tier's icon file exists and is a valid 256×256 ICO.

### TASK-18 Kiro Project Configuration
- [x] Create `.kiro/steering/product.md` with `inclusion: always` frontmatter.
- [x] Create `.kiro/steering/tech.md` with `inclusion: always` frontmatter.
- [x] Create `.kiro/steering/security.md` with `inclusion: always` frontmatter.
- [x] Create `.kiro/specs/cryptkeeper/requirements.md`.
- [x] Create `.kiro/specs/cryptkeeper/design.md`.
- [x] Create `.kiro/specs/cryptkeeper/tasks.md`.
- [x] Create `.kiro/hooks/verify-tests.json` for `PostFileSave` on `\.py$` files.
