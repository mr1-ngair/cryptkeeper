---
inclusion: always
---

# CryptKeeper — Product Overview

CryptKeeper is a local Windows desktop application for sealing folders behind Halloween guardian personas. It has no server component; all cryptography runs on the user's machine inside the pywebview process.

## Two-Mode Architecture

**Dashboard mode** (`main.py` → `app.py`) opens a full 1280×820 window backed by `ui/index.html`. The user browses a sidebar of registered vaults, picks one, and answers the guardian's security questions step-by-step to temporarily open or permanently remove the vault.

**Overlay mode** (`--overlay <path>` flag) opens a compact 760×480 frameless, transparent, always-on-top window backed by `ui/overlay.html`. The watcher module detects when a locked vault folder is opened in Windows Explorer and spawns the overlay subprocess so the guardian intercepts the user before they can browse plaintext files.

Both modes share the same `CryptKeeperAPI` class and the same vault/guardian back-end. Only the entry point, window geometry, and UI file differ.

## Guardian Tiers

| Tier | Guardian | Questions | Cooldown after fail | Attempt limit |
|------|----------|-----------|---------------------|---------------|
| LOW | Mischievous Ghost | 1 | none | none |
| MEDIUM | The Witch | 2 | 30 s | none |
| HIGH | The Gargoyle | 3 | 5 min | none |
| CRITICAL | The Grim Reaper | 3 + master passphrase | immediate lockdown | 3 |

## Vault Lifecycle

1. **Lock** — user picks a folder, sets tier and answers; vault encrypts every file to `.crypt`, writes `vault_meta.json` to `vault_metadata/<sha256-hash>/`, applies an `icacls` deny ACL and a custom folder icon.
2. **Temp-open** — answers verified, files decrypted in-place, ACL lifted, Explorer opened; a DPAPI-wrapped relock key is held in memory.
3. **Relock** — triggered manually or by the Explorer watcher; re-encrypts all plaintext files and re-applies ACL and folder skin.
4. **Permanent unlock** — answers verified, files decrypted, vault metadata deleted, folder returned to normal state.

## User Interface Principles

- Halloween aesthetic: dark background, teal/purple/amber/red accents per tier, inline SVG guardian illustrations.
- Guardian escalates visually (scale, vignette opacity, expression) on each wrong answer.
- Status bar always shows current encryption algorithm and vault state.
- All blocking work (lock, unlock, re-lock) runs in a `ThreadPoolExecutor`; the UI never freezes.
