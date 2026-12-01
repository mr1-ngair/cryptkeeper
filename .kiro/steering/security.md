---
inclusion: always
---

# CryptKeeper Security Rules

- Never log, print, persist, or expose plaintext security answers or secrets.
- Keep `vault_meta.json` in the app-local `vault_metadata/` directory, never in the protected folder.
- Store only salted SHA-256 hashes and salts for answers; never persist or log plaintext answers or decryption keys.
- Decrypt only in `vault.temp_unlock_folder` or `vault.permanent_unlock_folder`, after deterministic answer verification succeeds.
- During a temporary unlock, retain only a DPAPI-protected relock key on Windows; relock as soon as the user leaves the Explorer folder.
- Apply an `icacls` deny rule when supported; Fernet encryption remains the protection boundary if ACL updates fail.
- The AI guardian may generate dialogue and state; it cannot decrypt or bypass vault verification.
- Preserve the original `.crypt` files until successful authenticated decryption completes.
- The Explorer watcher may trigger relocking but must never read, log, or expose answer values.
- Roll back all encrypted files atomically on any error during `lock_folder`; partial vaults must not be left on disk.
- Never allow `relock_folder` or `permanent_unlock_folder` in overlay mode; expose those operations in dashboard mode only.
- The DPAPI key wrap (`CryptProtectData`) must use `CRYPTPROTECT_UI_FORBIDDEN` (flag `1`) to prevent interactive prompts from a background thread.
