# CryptKeeper — Requirements

## Introduction

CryptKeeper is a local-only Windows desktop application that encrypts folder contents and guards access behind Halloween-themed persona challenges. It runs entirely on the user's machine; no network calls are required during vault operations.

## Requirements

### REQ-1 Two-Mode Startup

The application must launch in one of two modes determined by the presence of the `--overlay <path>` command-line flag.

- **Dashboard mode** (default): a 1280×820 window backed by `ui/index.html` for browsing and managing all registered vaults.
- **Overlay mode** (`--overlay <path>`): a compact 760×480 frameless, transparent, always-on-top window backed by `ui/overlay.html` that prompts for answers before the user can browse a specific vault.

### REQ-2 Vault Locking

**Scenario**: A user selects a folder, chooses a guardian tier, provides security questions and answers, and clicks "Seal Folder".

- **Given** a plain folder containing arbitrary files  
- **When** the user submits valid questions and answers for the selected tier  
- **Then** every non-metadata file must be encrypted to a `.crypt` sibling using Fernet AES-128, an `icacls` deny ACL must be applied, and a custom folder icon must be set via `desktop.ini`.

Edge cases:
- If any `.crypt` file already exists, locking must abort without modifying files.
- If the folder already has `vault_meta.json`, the app must offer re-registration rather than re-encryption.
- On any error during encryption, all changes must be rolled back atomically (decrypt restored files, remove `.crypt` files, remove metadata, remove skin).

### REQ-3 Four Guardian Tiers

The system must support four importance levels, each with distinct question counts, cooldown behaviour, and guardian persona:

| Tier | Guardian | Questions | Cooldown | Attempt cap |
|------|----------|-----------|----------|-------------|
| LOW | Mischievous Ghost | 1 | none | none |
| MEDIUM | The Witch | 2 | 30 s after wrong answer | none |
| HIGH | The Gargoyle | 3 | 5 min after wrong answer | none |
| CRITICAL | The Grim Reaper | 3 + master passphrase | immediate lockdown | 3 |

CRITICAL vaults must require a master passphrase appended as a fourth answer entry.

### REQ-4 Guardian Escalation

**Scenario**: A user provides wrong answers.

- **Given** a locked vault selected in the UI  
- **When** each wrong answer is submitted  
- **Then** the guardian's stage must increment (0 → 3), scale must increase (1.0 → 1.9), vignette opacity must increase (0.0 → 0.55), and dialogue taunts must become shorter and more menacing.

At stage 3 (lockdown), the application window must be maximised and kept on top.

### REQ-5 Temporary Unlock

**Scenario**: A user provides all correct answers for a LOCKED vault.

- **Given** all answers verified against stored hashes  
- **When** `temp_unlock_folder` succeeds  
- **Then** all `.crypt` files must be decrypted in-place, the ACL deny rule removed, the folder skin removed, the vault status set to `TEMP_OPEN`, and Windows Explorer opened at the folder.

The Fernet key must be wrapped with Windows DPAPI (`CryptProtectData`) and stored in metadata as `wrapped_relock_key` for automatic relocking; plaintext keys must never be persisted.

### REQ-6 Automatic Relocking

**Scenario**: The Explorer watcher detects the vault folder is no longer active.

- **Given** a vault is in `TEMP_OPEN` state  
- **When** no Explorer window targeting the vault or its descendants is detected  
- **Then** `relock_folder` must re-encrypt all plaintext files, re-apply the ACL and folder skin, and update `vault_meta.json` back to `LOCKED`.

If any file is busy (Windows error 32/33), the system must defer relocking and retry rather than leaving a partial state.

### REQ-7 Permanent Unlock

**Scenario**: A user opts to permanently remove vault protection.

- **Given** all answers verified  
- **When** `permanent_unlock_folder` succeeds  
- **Then** files must be decrypted, `vault_meta.json` must be deleted, and the folder must be returned to a normal, unprotected state with no skin or ACL.

Permanent unlock must only be available in dashboard mode; the overlay must reject this operation.

### REQ-8 Overlay Mode Guardian Gate

**Scenario**: The Explorer watcher detects that a user has opened a locked vault folder.

- **Given** `watcher.py` finds a matching Explorer window  
- **When** the vault is in `LOCKED` state and overlay suppression is not active  
- **Then** the overlay subprocess must be spawned with `--overlay <path>`, presenting the guardian and the first security question.

Closing the overlay without unlocking must not modify vault state.

### REQ-9 Non-Blocking UI

All vault operations (lock, unlock, relock, permanent unlock) must run in the `_api_executor` `ThreadPoolExecutor`. The pywebview main thread must not be blocked. The front-end must be able to poll `poll_api_task(task_id)` for completion status.

### REQ-10 Vault Registry

A `vault_registry.json` file adjacent to `app.py` must persist the list of registered vault paths across sessions. On startup, the registry must be reconciled against the `vault_metadata/` directory; orphaned or unlocked entries must be pruned.

### REQ-11 Answer Privacy

- Plaintext answers must never be written to disk, logged, or included in any API response.
- Each answer must be stored as a salted SHA-256 hash with a unique 16-byte hex salt.
- Verification must use `secrets.compare_digest` to prevent timing attacks.

### REQ-12 Folder Skin

Each guardian tier must display a distinct custom icon in Windows Explorer via a `desktop.ini` file and `attrib +s +h`. The icon must be an `.ico` file at 256×256 pixels. The skin must be removed cleanly on unlock (temporary or permanent).

### REQ-13 Answer Normalisation

All answer comparisons must normalise whitespace (`strip()`) and case (`casefold()`) so that `  Midnight ` matches `midnight`.

### REQ-14 Hypothesis Property Tests

The test suite must include hypothesis-based property tests that verify:
- Lock → unlock round-trip preserves every byte of every file for arbitrary binary content.
- A wrong answer never causes decryption to succeed, for arbitrary binary payloads and arbitrary wrong-answer strings.
