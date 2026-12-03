# GrimVault

**A Windows desktop folder locker guarded by animated Halloween monsters.**  
GrimVault seals local folders with **Fernet (AES-128)** encryption, applies **NTFS directory locks**, and monitors Windows File Explorer in real time—summoning a floating **Guardian Overlay** to interrogate anyone who tries to open a protected vault.

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(64--bit)-0078D6?style=flat-square&logo=windows)](https://github.com/mr1-ngair/grimvault/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Encryption](https://img.shields.io/badge/Encryption-Fernet%20AES--128-2ea44f?style=flat-square)](https://cryptography.io/)
[![Release](https://img.shields.io/badge/Release-v1.1-8957e5?style=flat-square)](https://github.com/mr1-ngair/grimvault/releases/latest)

**[Download GrimVault v1.1 for Windows (.exe)](https://github.com/mr1-ngair/grimvault/releases/latest/download/GrimVault.exe)** · **[View All Releases](https://github.com/mr1-ngair/grimvault/releases/latest)**

---

## Features

* **Real Local Encryption:** Encrypts files inside sealed folders into `.crypt` payloads using `cryptography` (`Fernet` AES-128-CBC + HMAC-SHA256) with vault state stored in `vault_meta.json`.
* **Live File Explorer Monitoring:** Background Win32 watcher (`pywin32`) detects when a sealed folder is opened in Windows File Explorer and immediately triggers the interrogation gate.
* **Escalating Guardian Overlay:** Frameless desktop overlay (`pywebview` + WebView2) featuring tiered guardians—from *The Mischievous Ghost* on lower tiers to stricter high-security guardians—that react to wrong answers with escalating dialogue and cooldowns.
* **Custom Folder Skins & Access Controls:** Applies custom Halloween folder icons (`folder_skin.py`) alongside Windows NTFS permission rules while a vault is sealed.
* **Standalone Windows Build:** Ships as a single self-contained `GrimVault.exe` with isolated WebView2 cache storage and a native Win32 folder picker—no Python installation required.

---

## Quick Start (Standalone `.exe`)

1. Download **`GrimVault.exe`** from the **[Latest Release](https://github.com/mr1-ngair/grimvault/releases/latest)**.
2. Double-click **`GrimVault.exe`** to open the GrimVault dashboard.
   * *Note:* Because this is an unsigned hackathon build, Windows SmartScreen may prompt you. Click **More info → Run anyway**.
3. Click **Add & Lock Folder**, choose any test folder, assign a Guardian tier, and set your security question(s) and answer(s).
4. Seal the folder, then try opening it in **File Explorer** to summon the Guardian Overlay.

### System Requirements
* Windows 10 or Windows 11 (64-bit)
* Microsoft Edge WebView2 Runtime *(pre-installed on Windows 10/11)*

---

## Run from Source

```powershell
git clone [https://github.com/mr1-ngair/grimvault.git](https://github.com/mr1-ngair/grimvault.git)
cd grimvault
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
