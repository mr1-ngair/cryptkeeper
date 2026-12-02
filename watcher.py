"""Poll Windows Explorer and summon a guardian overlay for registered vaults.

Runs as a standalone OS process launched by app.py (dashboard mode only).
Never imported into app.py to keep win32com COM polling out of the WebView2
message pump process.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import vault
from guardians import PERSONAS


PROJECT_DIR = Path(__file__).resolve().parent
APP_PATH = PROJECT_DIR / "app.py"
REGISTRY = PROJECT_DIR / "vault_registry.json"
IPC_HOST = "127.0.0.1"
IPC_PORT = 47631
POLL_SECONDS = 1.0
COOLDOWN_SECONDS = 60
TEMP_UNLOCK_GRACE_SECONDS = 5
RELOCK_RETRY_SECONDS = 2
LOGGER = logging.getLogger("grimvault.watcher")
MUTEX_NAME = "Local\\GrimVaultExplorerWatcher"
ACTIVE_OVERLAY_PIDS: dict[str, subprocess.Popen] = {}
PERSONA_NAME_BY_IMPORTANCE = {
    importance: persona["name"] for importance, persona in PERSONAS.items()
}

# ---------------------------------------------------------------------------
# mtime-based vault registry cache: avoids re-reading disk every 1-second poll
# ---------------------------------------------------------------------------
_registry_cache: tuple[float, list[str]] | None = None  # (mtime, paths)


def _normalize_registered_path(path: str | Path) -> str:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = PROJECT_DIR / candidate
    return vault.normalize_path(candidate)


try:
    import pythoncom
    from win32com.client import Dispatch
except ImportError:
    pythoncom = None
    Dispatch = None


def _registered_vaults() -> list[dict]:
    global _registry_cache

    # Read registry only when the file has changed on disk.
    registry_paths: list[str] = []
    try:
        mtime = REGISTRY.stat().st_mtime
        if _registry_cache is not None and _registry_cache[0] == mtime:
            registry_paths = _registry_cache[1]
        else:
            raw = json.loads(REGISTRY.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                registry_paths = [p for p in raw if isinstance(p, str)]
            else:
                LOGGER.error("Vault registry must contain a JSON list: %s", REGISTRY)
            _registry_cache = (mtime, registry_paths)
    except FileNotFoundError:
        _registry_cache = None
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.error("Cannot read vault registry: %s", exc)
        _registry_cache = None

    candidates = {_normalize_registered_path(path) for path in registry_paths}
    candidates.update(vault.list_vault_paths())
    registered: list[dict] = []
    for normalized in candidates:
        try:
            info = vault.get_vault_info(normalized)
            if info["status"] in {"LOCKED", "TEMP_OPEN"}:
                registered.append(info)
        except PermissionError:
            LOGGER.warning("Could not read registered vault metadata: %s", normalized)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return registered


def _registered_locked_vaults() -> list[Path]:
    return [
        Path(info["path"])
        for info in _registered_vaults()
        if info["status"] == "LOCKED"
    ]


def _foreground_window_handle() -> int:
    if os.name != "nt":
        return 0
    return int(ctypes.windll.user32.GetForegroundWindow())


def _explorer_observations(
    foreground_handle: int | None = None,
) -> tuple[list[Path], list[Path]]:
    if Dispatch is None:
        return [], []

    navigation_paths: list[Path] = []
    selected_paths: list[Path] = []
    if foreground_handle is None:
        foreground_handle = _foreground_window_handle()
    try:
        shell = Dispatch("Shell.Application")
        for window in shell.Windows():
            try:
                location = window.LocationURL
                parsed = urlparse(location)
                if parsed.scheme.casefold() == "file":
                    path = Path(url2pathname(unquote(parsed.path)))
                    navigation_paths.append(Path(vault.normalize_path(path)))
            except Exception:
                pass
            try:
                handle = int(window.HWND)
                if handle != foreground_handle:
                    continue
                for item in window.Document.SelectedItems():
                    selected_path = Path(item.Path)
                    selected_paths.append(Path(vault.normalize_path(selected_path)))
            except Exception:
                continue
    except Exception as exc:
        LOGGER.warning("Explorer window enumeration failed: %s", exc)
    return navigation_paths, selected_paths


def _explorer_paths() -> list[Path]:
    navigation, selected = _explorer_observations()
    return navigation + selected


def _contains_vault_path(paths: list[Path], folder: Path) -> bool:
    return any(_inside_vault(candidate, folder) for candidate in paths)


def should_relock_temporary_vault(
    open_paths: list[Path],
    folder: Path,
    seen_open: set[str],
    unlocked_at: float,
    now: float,
) -> bool:
    key = vault.normalize_path(folder)
    if _contains_vault_path(open_paths, folder):
        seen_open.add(key)
        return False
    return key in seen_open and now - unlocked_at >= TEMP_UNLOCK_GRACE_SECONDS


def _notify_dashboard_relocked(folder: Path, guardian: str) -> None:
    payload = json.dumps({
        "event": "auto_relocked",
        "path": vault.normalize_path(folder),
        "guardian": guardian,
    }).encode("utf-8")
    try:
        with socket.create_connection((IPC_HOST, IPC_PORT), timeout=0.4) as connection:
            connection.sendall(payload)
            connection.recv(256)
    except OSError:
        pass


def _active_window_title() -> str:
    if os.name != "nt":
        return ""
    user32 = ctypes.windll.user32
    handle = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(handle)
    if not length:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(handle, buffer, length + 1)
    return buffer.value.strip()


def _title_matches_vault(title: str, vault_path: Path) -> bool:
    normalized_title = title.casefold().strip()
    for suffix in (" - file explorer", " - windows explorer"):
        if normalized_title.endswith(suffix):
            normalized_title = normalized_title[: -len(suffix)].strip()
    path_text = vault.normalize_path(vault_path)
    return (
        vault.normalize_path(normalized_title) == path_text
        or normalized_title == vault_path.name.casefold()
    )


def _inside_vault(candidate: Path, vault_path: Path) -> bool:
    candidate_text = vault.normalize_path(candidate)
    root_text = vault.normalize_path(vault_path).rstrip(os.sep)
    return candidate_text == root_text or candidate_text.startswith(root_text + os.sep)


def find_open_vault(open_paths: list[Path], vault_paths: list[Path],
                    active_title: str = "") -> Path | None:
    for candidate in open_paths:
        for root in sorted(vault_paths, key=lambda path: len(str(path)), reverse=True):
            if _inside_vault(candidate, root):
                return root
    if active_title:
        for root in vault_paths:
            if _title_matches_vault(active_title, root):
                return root
    return None


def newly_opened_vaults(
    matches: dict[str, Path],
    previously_open: set[str],
    last_trigger: dict[str, float],
    now: float,
) -> list[tuple[str, Path]]:
    return [
        (key, folder)
        for key, folder in matches.items()
        if key not in previously_open
        and now - last_trigger.get(key, 0) >= COOLDOWN_SECONDS
    ]


def _overlay_lock_path(normalized_path: str) -> Path:
    """Return the per-vault overlay lock file path (mirrors app.py logic)."""
    import hashlib
    key = hashlib.sha256(normalized_path.encode()).hexdigest()[:16]
    return PROJECT_DIR / "overlay_locks" / f"{key}.lock"


def _overlay_pid_running(pid: int) -> bool:
    """Return True if the given PID is still active on Windows."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except (ProcessLookupError, PermissionError):
            return False
    import ctypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return False
    exit_code = ctypes.c_ulong(0)
    still_active = ctypes.windll.kernel32.GetExitCodeProcess(
        handle, ctypes.byref(exit_code)
    )
    ctypes.windll.kernel32.CloseHandle(handle)
    return bool(still_active) and exit_code.value == 259  # STILL_ACTIVE


def _launch_gate(path: Path) -> subprocess.Popen:
    normalized = vault.normalize_path(path)

    # Check the in-process table first (fastest).
    existing = ACTIVE_OVERLAY_PIDS.get(normalized)
    if existing is not None:
        if existing.poll() is None:
            return existing
        ACTIVE_OVERLAY_PIDS.pop(normalized, None)

    # Check the on-disk lock file so we don't duplicate across watcher restarts.
    lock_path = _overlay_lock_path(normalized)
    try:
        existing_pid = int(lock_path.read_text(encoding="utf-8").strip())
        if _overlay_pid_running(existing_pid):
            LOGGER.debug("[WATCHER] Overlay already running for %s (pid=%s)", normalized, existing_pid)
            # Return a fake sentinel so callers don't error
            return ACTIVE_OVERLAY_PIDS.get(normalized) or subprocess.Popen.__new__(subprocess.Popen)
        lock_path.unlink(missing_ok=True)
        LOGGER.info("[WATCHER] Removed stale overlay lock (pid=%s) for %s", existing_pid, normalized)
    except (FileNotFoundError, ValueError, OSError):
        pass

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        [sys.executable, str(APP_PATH), "--overlay", "--target", normalized],
        cwd=str(PROJECT_DIR),
        close_fds=True,
        creationflags=creation_flags,
    )
    ACTIVE_OVERLAY_PIDS[normalized] = process
    message = f"[WATCHER] Locked folder accessed: {normalized} -> summoning overlay"
    print(message, flush=True)
    LOGGER.info(message)
    return process


def forward_target_to_existing_app(path: str | Path) -> bool:
    payload = json.dumps({"path": vault.normalize_path(path)}).encode("utf-8")
    try:
        with socket.create_connection((IPC_HOST, IPC_PORT), timeout=0.4) as connection:
            connection.sendall(payload)
            response = connection.recv(256)
        return json.loads(response.decode("utf-8")).get("ok") is True
    except (OSError, ValueError, json.JSONDecodeError):
        return False


def _acquire_watcher_mutex() -> int | None:
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_wchar_p,
    ]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, True, MUTEX_NAME)
    if not handle:
        raise OSError(ctypes.get_last_error(), "Could not create watcher mutex")
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(ctypes.c_void_p(handle))
        return None
    return int(handle)


def run() -> None:
    if os.name != "nt":
        raise OSError("GrimVault folder-open watcher is supported on Windows only")
    mutex = _acquire_watcher_mutex()
    if mutex is None:
        LOGGER.info("Another GrimVault watcher is already running")
        return
    com_initialized = False
    last_trigger: dict[str, float] = {}
    previously_open: set[str] = set()
    seen_unlocked_open: set[str] = set()
    next_relock_attempt: dict[str, float] = {}
    LOGGER.info("Watching Explorer for locked GrimVault folders")
    try:
        # CoInitialize must live in a try/finally so CoUninitialize is always
        # called even if the loop exits via an unhandled exception.
        if pythoncom is not None:
            try:
                pythoncom.CoInitialize()
                com_initialized = True
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("COM initialisation failed; falling back to title-bar heuristic: %s", exc)
        while True:
            registered = _registered_vaults()
            locked_infos = [
                info for info in registered if info["status"] == "LOCKED"
            ]
            temp_infos = [
                info for info in registered if info["status"] == "TEMP_OPEN"
            ]
            vault_paths = [Path(info["path"]) for info in locked_infos]
            navigation_paths, selected_paths = _explorer_observations()
            active_title = _active_window_title() if Dispatch is None else ""
            observed_paths = navigation_paths + selected_paths

            now = time.monotonic()
            wall_now = time.time()
            active_temp_keys = set()
            for info in temp_infos:
                folder = Path(info["path"])
                key = vault.normalize_path(folder)
                active_temp_keys.add(key)
                try:
                    unlocked_at = float(info.get("temp_unlocked_at") or wall_now)
                except (TypeError, ValueError):
                    unlocked_at = wall_now
                if not should_relock_temporary_vault(
                    navigation_paths,
                    folder,
                    seen_unlocked_open,
                    unlocked_at,
                    wall_now,
                ):
                    continue

                if now < next_relock_attempt.get(key, 0):
                    continue
                result = vault.relock_folder(folder)
                if result["ok"]:
                    seen_unlocked_open.discard(key)
                    next_relock_attempt.pop(key, None)
                    guardian = PERSONA_NAME_BY_IMPORTANCE.get(
                        str(info.get("importance", "LOW")).upper(),
                        "its guardian",
                    )
                    message = f"[AUTO-RELOCK] {folder} re-sealed by {guardian}"
                    print(message, flush=True)
                    LOGGER.info(message)
                    _notify_dashboard_relocked(folder, guardian)
                elif result["busy"]:
                    next_relock_attempt[key] = now + RELOCK_RETRY_SECONDS
                    LOGGER.info(
                        "Vault still in use; retrying auto-relock in %ss: %s",
                        RELOCK_RETRY_SECONDS,
                        folder,
                    )
                else:
                    next_relock_attempt[key] = now + RELOCK_RETRY_SECONDS
                    LOGGER.error(
                        "Could not auto-relock %s: %s",
                        folder,
                        result.get("error", "unknown vault error"),
                    )

            for key in list(seen_unlocked_open):
                if key not in active_temp_keys:
                    seen_unlocked_open.discard(key)
                    next_relock_attempt.pop(key, None)

            matches = {
                vault.normalize_path(match): match
                for candidate in navigation_paths
                if (match := find_open_vault([candidate], vault_paths)) is not None
            }
            for candidate in selected_paths:
                match = find_open_vault([candidate], vault_paths)
                if match is not None:
                    matches[vault.normalize_path(match)] = match
            if active_title:
                match = find_open_vault([], vault_paths, active_title)
                if match is not None:
                    matches[vault.normalize_path(match)] = match

            # Remove any vaults that are currently TEMP_OPEN from the trigger
            # set — they have already been unlocked and should not spawn an
            # overlay guard while the user is browsing their files.
            temp_open_keys = {vault.normalize_path(info["path"]) for info in temp_infos}
            for key in temp_open_keys:
                matches.pop(key, None)

            suppressed = set()
            for info in locked_infos:
                if not info.get("suppress_overlay_until_exit"):
                    continue
                folder = Path(info["path"])
                key = vault.normalize_path(folder)
                if _contains_vault_path(observed_paths, folder) or (
                    active_title and _title_matches_vault(active_title, folder)
                ):
                    suppressed.add(key)
                else:
                    try:
                        vault.clear_overlay_suppression(folder)
                    except (OSError, ValueError) as exc:
                        LOGGER.warning("Could not clear overlay suppression for %s: %s", folder, exc)
            for key in suppressed:
                matches.pop(key, None)

            for key, matched in newly_opened_vaults(
                matches, previously_open, last_trigger, now
            ):
                try:
                    _launch_gate(matched)
                    last_trigger[key] = now
                except OSError as exc:
                    LOGGER.error("Could not summon the GrimVault gate: %s", exc)
            previously_open = set(matches)
            time.sleep(POLL_SECONDS)
    finally:
        if com_initialized and pythoncom is not None:
            pythoncom.CoUninitialize()
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.ReleaseMutex(ctypes.c_void_p(mutex))
        kernel.CloseHandle(ctypes.c_void_p(mutex))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
