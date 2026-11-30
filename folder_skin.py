"""Windows File Explorer appearance for CryptKeeper vault folders."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
ICON_NAMES = {
    "LOW": "ghost.ico",
    "MEDIUM": "witch.ico",
    "HIGH": "gargoyle.ico",
    "CRITICAL": "reaper.ico",
}
MARKER_NAME = "README_LOCKED_BY_CRYPTKEEPER.txt"
DESKTOP_INI = "desktop.ini"


def icon_path_for(importance: str) -> Path:
    try:
        filename = ICON_NAMES[importance.upper()]
    except KeyError as exc:
        raise ValueError(f"Unknown vault importance: {importance}") from exc
    return PROJECT_DIR / "assets" / "icons" / filename


def _attrib(*arguments: str) -> None:
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            ["attrib", *arguments],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            creationflags=creation_flags,
        )
    except subprocess.TimeoutExpired as exc:
        raise OSError("attrib timed out after 5 seconds") from exc
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise OSError(detail or f"attrib exited with code {completed.returncode}")


def _notify_shell(folder: Path) -> None:
    if os.name != "nt":
        return
    import ctypes

    SHCNE_UPDATEITEM = 0x00002000
    SHCNF_PATHW = 0x0005
    ctypes.windll.shell32.SHChangeNotify(
        SHCNE_UPDATEITEM, SHCNF_PATHW, str(folder), None
    )


def apply_folder_skin(folder: str | Path, importance: str) -> None:
    folder_path = Path(os.path.normcase(os.path.abspath(os.fspath(folder))))
    marker = folder_path / MARKER_NAME
    desktop_ini = folder_path / DESKTOP_INI
    icon_path = icon_path_for(importance)

    if not icon_path.is_file():
        raise FileNotFoundError(f"Guardian icon is missing: {icon_path}")
    if marker.exists() or desktop_ini.exists():
        raise FileExistsError("Folder already contains a CryptKeeper skin file")

    try:
        marker.write_text(
            "This folder is sealed by CryptKeeper.\n"
            "Open CryptKeeper and answer the assigned security questions to unlock it.\n",
            encoding="utf-8",
        )
        if os.name == "nt":
            desktop_ini.write_text(
                "[.ShellClassInfo]\r\n"
                f"IconResource={icon_path.resolve()},0\r\n",
                encoding="utf-16",
            )
            _attrib("+s", str(folder_path))
            _attrib("+h", "+s", str(desktop_ini))
            _notify_shell(folder_path)
    except Exception as original:
        cleanup_errors: list[str] = []
        if desktop_ini.exists():
            try:
                if os.name == "nt":
                    _attrib("-h", "-s", str(desktop_ini))
                desktop_ini.unlink()
            except OSError as exc:
                cleanup_errors.append(f"Could not remove desktop.ini: {exc}")
        if marker.exists():
            try:
                marker.unlink()
            except OSError as exc:
                cleanup_errors.append(f"Could not remove lock notice: {exc}")
        if os.name == "nt":
            try:
                _attrib("-s", str(folder_path))
            except OSError as exc:
                cleanup_errors.append(f"Could not restore folder attributes: {exc}")
        if cleanup_errors:
            raise OSError(
                f"{original}; skin rollback incomplete: {'; '.join(cleanup_errors)}"
            ) from original
        raise


def remove_folder_skin(folder: str | Path) -> list[str]:
    folder_path = Path(os.path.normcase(os.path.abspath(os.fspath(folder))))
    errors: list[str] = []
    desktop_ini = folder_path / DESKTOP_INI
    marker = folder_path / MARKER_NAME
    had_skin = desktop_ini.exists() or marker.exists()

    if os.name == "nt" and desktop_ini.exists():
        try:
            _attrib("-h", "-s", str(desktop_ini))
            desktop_ini.unlink()
        except OSError as exc:
            errors.append(f"Could not remove desktop.ini: {exc}")

    if marker.exists():
        try:
            marker.unlink()
        except OSError as exc:
            errors.append(f"Could not remove lock notice: {exc}")

    if os.name == "nt" and had_skin:
        try:
            _attrib("-s", str(folder_path))
            _notify_shell(folder_path)
        except OSError as exc:
            errors.append(f"Could not restore folder attributes: {exc}")
    return errors
