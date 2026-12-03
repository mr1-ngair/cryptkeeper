"""GrimVault local desktop application."""

from __future__ import annotations

import atexit
import json
import os
import argparse
import logging
import subprocess
import sys
import threading
import uuid
import time
from concurrent.futures import Future, ThreadPoolExecutor
from functools import wraps
from pathlib import Path
from typing import Any

import webview

import vault
from guardians import DynamicGuardian, PERSONAS


IS_FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
UI_DIR = BASE_DIR / "ui"
ASSETS_DIR = BASE_DIR / "assets"

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))) / "GrimVault"
DATA_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_DIR = BASE_DIR
STATE_DIR = DATA_DIR if IS_FROZEN else PROJECT_DIR

REGISTRY = Path(vault.normalize_path(STATE_DIR / "vault_registry.json"))
LOGGER = logging.getLogger("grimvault.app")


def _trace_api(method):
    @wraps(method)
    def traced(*args, **kwargs):
        name = method.__name__
        started = time.perf_counter()
        print(f"[TRACE] start {name}", flush=True)
        try:
            return method(*args, **kwargs)
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            print(f"[TRACE] end {name} ({elapsed:.1f}ms)", flush=True)

    return traced


def _normalize_registered_path(path: str | Path) -> str:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = STATE_DIR / candidate
    return vault.normalize_path(candidate)


class GrimVaultAPI:
    def __init__(
        self, overlay_mode: bool = False, overlay_target: str | None = None
    ) -> None:
        self.guardians: dict[str, DynamicGuardian] = {}
        self.window: Any = None
        self.overlay_mode = overlay_mode
        self.overlay_target = (
            vault.normalize_path(overlay_target) if overlay_target else None
        )
        self._api_executor = ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="grimvault-api"
        )
        self._api_tasks: dict[str, Future] = {}
        self._api_tasks_lock = threading.Lock()
        self._async_api = False
        self.active_vault: str | None = None
        self.normal_window_size = (1280, 820)
        self.expanded_window_size = (1440, 900)
        self._window_stage = 0
        self._window_maximized = False

    @_trace_api
    def enable_async_api(self) -> None:
        self._async_api = True

    def _queue_api_task(self, action: str, function, *args, **kwargs) -> dict[str, Any]:
        task_id = uuid.uuid4().hex

        def run_task():
            return function(*args, **kwargs)

        future = self._api_executor.submit(run_task)
        with self._api_tasks_lock:
            self._api_tasks[task_id] = future

        return {"pending": True, "task_id": task_id, "action": action}

    def _dispatch_api_action(self, action: str, function, *args, **kwargs):
        if self._async_api:
            return self._queue_api_task(action, function, *args, **kwargs)
        return function(*args, **kwargs)

    def poll_api_task(self, task_id: str) -> dict[str, Any]:
        with self._api_tasks_lock:
            future = self._api_tasks.get(task_id)
        if future is None:
            return {"done": False, "error": "Unknown or expired background task"}
        if not future.done():
            return {"done": False}
        with self._api_tasks_lock:
            self._api_tasks.pop(task_id, None)
        try:
            return {"done": True, "result": future.result()}
        except Exception as exc:
            LOGGER.exception("Background API task failed")
            return {"done": True, "result": {"success": False, "error": str(exc)}}

    def _apply_guardian_window_state(self, guardian_state: dict[str, Any]) -> None:
        stage = int(guardian_state.get("stage", 0))
        window = self.window
        if window is None:
            self._window_stage = stage
            return
        if self.overlay_mode:
            window.on_top = True
            self._window_stage = stage
            return

        try:
            is_maximized = self._window_maximized or bool(
                getattr(window, "maximized", False)
            )
            if stage >= 2:
                window.on_top = True
                window.show()
                if stage == 3:
                    if not is_maximized:
                        window.maximize()
                        self._window_maximized = True
                elif self._window_stage < 2 and not is_maximized:
                    window.resize(*self.expanded_window_size)
            elif self._window_stage >= 2:
                window.on_top = False
                window.restore()
                window.resize(*self.normal_window_size)
                self._window_maximized = False
        except Exception:
            LOGGER.exception("Could not update the interrogation window for escalation")
        self._window_stage = stage

    def _guardian_for(self, path: str, importance: str) -> DynamicGuardian:
        guardian = self.guardians.get(path)
        if guardian is None:
            guardian = DynamicGuardian(importance)
            self.guardians[path] = guardian
        return guardian

    def _read_registry(self) -> list[str]:
        paths: set[str] = set()
        registry_exists = REGISTRY.is_file()
        try:
            registered = json.loads(REGISTRY.read_text(encoding="utf-8"))
            if not isinstance(registered, list):
                raise ValueError("Vault registry must contain a JSON list")
            paths.update(_normalize_registered_path(path) for path in registered)
        except FileNotFoundError:
            pass
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
            LOGGER.warning("Could not read vault registry %s: %s", REGISTRY, exc)

        paths.update(vault.list_vault_paths())

        valid = []
        for path in paths:
            try:
                if vault.get_vault_info(path)["status"] in {"LOCKED", "TEMP_OPEN"}:
                    valid.append(path)
            except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
                continue
        if not registry_exists or set(valid) != paths:
            try:
                self._write_registry(valid)
            except OSError as exc:
                LOGGER.warning("Could not reconcile vault registry: %s", exc)
        return sorted(set(valid))

    def _write_registry(self, paths: list[str]) -> None:
        REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        normalized = sorted({_normalize_registered_path(path) for path in paths})
        temporary = REGISTRY.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(normalized, indent=2), encoding="utf-8")
        temporary.replace(REGISTRY)
    
    @_trace_api
    def get_folders(self) -> dict[str, Any]:
        folders = []
        for path_text in self._read_registry():
            try:
                info = vault.get_vault_info(path_text)
                folders.append(info)
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                continue
        registered = [
            folder
            for folder in folders
            if folder["status"] in {"LOCKED", "TEMP_OPEN"}
        ]
        registered_paths = [folder["path"] for folder in registered]
        if registered_paths != self._read_registry():
            try:
                self._write_registry(registered_paths)
            except OSError as exc:
                LOGGER.warning("Could not update vault registry: %s", exc)
        return {
            "folders": registered,
            "activity": "Vault registry reconciled with folder metadata",
        }
    
    
    @_trace_api
    def select_folder(self) -> dict[str, Any]:
        if self.window is None:
            return {"selected": False, "error": "The GrimVault window is not ready"}
        try:
            if os.name == "nt":
                import pythoncom
                import win32com.client

                pythoncom.CoInitialize()
                try:
                    shell = win32com.client.Dispatch("Shell.Application")
                    picked = shell.BrowseForFolder(
                        0,
                        "Select a folder to seal with GrimVault",
                        0x0040 | 0x0010,
                        0,
                    )
                    result = [picked.Self.Path] if picked is not None else None
                finally:
                    pythoncom.CoUninitialize()
            else:
                result = self.window.create_file_dialog(
                    webview.FileDialog.FOLDER,
                    allow_multiple=False,
                )
        except Exception as exc:
            LOGGER.exception("Could not open the folder picker")
            return {"selected": False, "error": f"Could not open folder picker: {exc}"}
        if not result:
            return {"selected": False}
        folder = Path(result[0])
        try:
            entries = sorted(folder.iterdir(), key=lambda entry: (not entry.is_dir(), entry.name.casefold()))
            preview = [
                {"name": entry.name, "directory": entry.is_dir()}
                for entry in entries[:50]
            ]
            return {
                "selected": True,
                "path": str(folder),
                "name": folder.name,
                "preview": preview,
                "preview_truncated": len(entries) > 50,
            }
        except OSError as exc:
            return {"selected": False, "error": f"Cannot preview folder: {exc}"}
        
    @_trace_api
    def lock_folder(self, folder_path: str, importance: str, questions: list[str],
                    answers: list[str], master_passphrase: str | None = None) -> dict[str, Any]:
        return self._dispatch_api_action(
            "lock_folder",
            self._lock_folder_sync,
            folder_path,
            importance,
            questions,
            answers,
            master_passphrase,
        )

    def _lock_folder_sync(self, folder_path: str, importance: str, questions: list[str],
                          answers: list[str], master_passphrase: str | None = None) -> dict[str, Any]:
        importance = importance.upper()
        if importance not in PERSONAS:
            return {"ok": False, "error": "Invalid vault importance"}

        expected_count = PERSONAS[importance]["questions"]
        if len(questions) != expected_count or len(answers) != expected_count:
            return {
                "ok": False,
                "error": f"{importance} vaults require exactly {expected_count} custom question and answer pair(s)",
            }
        questions = [question.strip() for question in questions]
        if importance == "CRITICAL":
            if not master_passphrase or not master_passphrase.strip():
                return {"ok": False, "error": "A master passphrase is required"}
            questions = questions + ["Master passphrase"]
            answers = list(answers) + [master_passphrase]

        normalized_folder = vault.normalize_path(folder_path)
        folder = Path(normalized_folder)
        try:
            if vault.has_vault_metadata(folder):
                existing = vault.get_vault_info(normalized_folder)
                if existing["status"] in {"LOCKED", "TEMP_OPEN"}:
                    paths = self._read_registry()
                    paths.append(normalized_folder)
                    registry_warning = None
                    try:
                        self._write_registry(paths)
                    except OSError as exc:
                        registry_warning = f"Vault found, but registry update failed: {exc}"
                    folders = self.get_folders()["folders"]
                    if not any(item["path"] == normalized_folder for item in folders):
                        folders.append(existing)
                    return {
                        "ok": True,
                        "re_registered": True,
                        "folder": existing,
                        "folders": folders,
                        "activity": f"Re-registered locked vault {folder.name}",
                        "warning": registry_warning,
                    }
                return {
                    "ok": False,
                    "error": "This folder already has GrimVault metadata but is unlocked. Select a different folder or lock it through a supported re-lock workflow.",
                }

            if folder.is_dir() and any(
                item.is_file() and item.suffix.casefold() == ".crypt"
                for item in folder.rglob("*")
            ):
                return {
                    "ok": False,
                    "error": (
                        "This folder contains encrypted .crypt files but no vault_meta.json. "
                        "Re-locking would risk data loss. Restore the matching metadata backup first."
                    ),
                }

            vault.lock_folder(normalized_folder, importance, answers, questions)
            paths = self._read_registry()
            paths.append(normalized_folder)
            registry_warning = None
            try:
                self._write_registry(paths)
            except OSError as exc:
                registry_warning = f"Vault locked, but registry update failed: {exc}"
            guardian = DynamicGuardian(importance)
            state = guardian.assign_importance(importance)
            state["mood"] = "idle"
            self.guardians[normalized_folder] = guardian
            updated_folders = self.get_folders()["folders"]
            if not any(item["path"] == normalized_folder for item in updated_folders):
                updated_folders.append(vault.get_vault_info(normalized_folder))
            return {
                "ok": True,
                "guardian": state,
                "folder": vault.get_vault_info(normalized_folder),
                "folders": updated_folders,
                "activity": f"Locked {folder.name} with Fernet",
                "warning": registry_warning,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    @_trace_api
    def get_vault(self, folder_path: str) -> dict[str, Any]:
        target = vault.normalize_path(folder_path)
        selected_folder = None
        for folder in self.get_folders()["folders"]:
            if vault.normalize_path(folder["path"]) == target:
                selected_folder = folder
                break
        if selected_folder is None:
            return {"error": "This folder is not registered as a GrimVault vault"}

        if self.active_vault != target:
            previous = self.guardians.get(self.active_vault or "")
            if previous is not None:
                previous.reset_escalation()
        guardian = self._guardian_for(target, selected_folder["importance"])
        guardian.reset_escalation()
        self.active_vault = target
        questions = selected_folder["questions"]
        current_question = questions[0] if questions else ""
        state = (
            guardian.on_question_asked(current_question, 1, len(questions))
            if selected_folder["status"] == "LOCKED" and questions
            else guardian.state("folder_selected")
        )
        self._apply_guardian_window_state(state)
        return {"folder": selected_folder, "guardian": state}

    @_trace_api
    def get_overlay_state(self) -> dict[str, Any]:
        if not self.overlay_mode or not self.overlay_target:
            return {"error": "Overlay target is not configured"}
        try:
            info = vault.get_vault_info(self.overlay_target)
        except (OSError, ValueError) as exc:
            return {"error": f"Could not read overlay vault metadata: {exc}"}
        if info["status"] != "LOCKED":
            return {"error": "Overlay target is not a locked GrimVault vault"}
        if self.active_vault != self.overlay_target:
            previous = self.guardians.get(self.active_vault or "")
            if previous is not None:
                previous.reset_escalation()
        guardian = self._guardian_for(self.overlay_target, info["importance"])
        self.active_vault = self.overlay_target
        questions = info["questions"]
        current_question = questions[0] if questions else ""
        state = guardian.on_question_asked(current_question, 1, len(questions))
        self._apply_guardian_window_state(state)
        return {
            "folder": info,
            "guardian": state,
            "level": state["importance"],
            "current_question": current_question,
            "step": 1,
            "total_steps": len(questions),
            "dialogue": state["dialogue"],
            "expression": state["expression"],
            "scale": state["scale"],
        }

    @_trace_api
    def ask_question(self, folder_path: str, step: int) -> dict[str, Any]:
        path = vault.normalize_path(folder_path)
        try:
            info = vault.get_vault_info(path)
        except (OSError, ValueError) as exc:
            return {"success": False, "error": f"Could not read vault metadata: {exc}"}
        questions = info["questions"]
        if (
            info["status"] != "LOCKED"
            or not isinstance(step, int)
            or isinstance(step, bool)
            or not 0 <= step < len(questions)
        ):
            return {"success": False, "error": "Security question step is outside the configured range"}
        guardian = self._guardian_for(path, info["importance"])
        state = guardian.on_question_asked(questions[step], step + 1, len(questions))
        self._apply_guardian_window_state(state)
        return {
            "success": True,
            "current_question": questions[step],
            "step": step + 1,
            "total_steps": len(questions),
            "guardian": state,
        }

    @_trace_api
    def submit_answer(self, folder_path: str, answer: str, step: int = 0) -> dict[str, Any]:
        return self._dispatch_api_action(
            "submit_answer", self._submit_answer_sync, folder_path, answer, step
        )

    def _submit_answer_sync(self, folder_path: str, answer: str, step: int = 0) -> dict[str, Any]:
        path = vault.normalize_path(folder_path)
        try:
            info = vault.get_vault_info(path)
        except (OSError, ValueError) as exc:
            return {
                "success": False,
                "error": f"Could not read vault metadata: {exc}",
                "activity": "Vault metadata error",
            }
        guardian = self._guardian_for(path, info["importance"])
        questions = info["questions"]
        total_steps = len(questions)
        if info["status"] != "LOCKED":
            return {"success": False, "error": "This vault is already unlocked"}
        if not isinstance(step, int) or isinstance(step, bool) or not 0 <= step < total_steps:
            return {"success": False, "error": "Security question step is outside the configured range"}
        current_question = questions[step]
        if not isinstance(answer, str) or not answer.strip():
            return {
                "success": False,
                "error": "A non-empty answer is required",
                "guardian": guardian.state(
                    "answer_rejected", current_question, step + 1, total_steps
                ),
            }
        if guardian.is_cooling_down():
            state = guardian.state(
                "cooldown", current_question, step + 1, total_steps
            )
            self._apply_guardian_window_state(state)
            return {
                "success": False,
                "guardian": state,
                "remaining": guardian.cooldown_remaining(),
                "activity": "Guardian cooldown active",
            }
        try:
            correct = vault.verify_answer_for_step(path, answer, step)
        except (OSError, ValueError) as exc:
            return {
                "success": False,
                "error": f"Could not verify this answer: {exc}",
                "activity": "Vault verification error",
            }
        if not correct:
            state = guardian.on_wrong_answer(
                current_question, step + 1, total_steps
            )
            self._apply_guardian_window_state(state)
            return {
                "success": False,
                "guardian": state,
                "remaining": guardian.cooldown_remaining(),
                "activity": "Wrong answer rejected",
            }

        complete = step + 1 == total_steps
        next_question = current_question if complete else questions[step + 1]
        next_step = step + 1 if complete else step + 2
        state = guardian.on_correct_answer(
            next_question, next_step, total_steps
        )
        self._apply_guardian_window_state(state)
        return {
            "success": True,
            "complete": complete,
            "guardian": state,
            "step": next_step,
            "total_steps": total_steps,
            "current_question": next_question,
            "activity": "Answer accepted",
        }

    @_trace_api
    def unlock_folder(self, folder_path: str, answers: list[str]) -> dict[str, Any]:
        return self._dispatch_api_action(
            "temp_unlock_folder",
            self._unlock_folder_sync,
            folder_path,
            answers,
        )

    @_trace_api
    def temp_unlock_folder(self, folder_path: str, answers: list[str]) -> dict[str, Any]:
        return self.unlock_folder(folder_path, answers)

    def _unlock_folder_sync(self, folder_path: str, answers: list[str]) -> dict[str, Any]:
        path = vault.normalize_path(folder_path)
        try:
            info = vault.get_vault_info(path)
        except (OSError, ValueError) as exc:
            return {
                "success": False,
                "error": f"Could not read vault metadata: {exc}",
                "activity": "Vault metadata error",
            }
        guardian = self._guardian_for(path, info["importance"])

        if info["status"] != "LOCKED":
            return {"success": False, "error": "This vault is not locked"}
        if guardian.is_cooling_down():
            state = guardian.state("cooldown")
            self._apply_guardian_window_state(state)
            return {
                "success": False,
                "guardian": state,
                "remaining": guardian.cooldown_remaining(),
                "activity": "Guardian cooldown active",
            }

        try:
            if vault.temp_unlock_folder(path, answers):
                questions = info["questions"]
                state = guardian.on_correct_answer(
                    questions[-1] if questions else "",
                    len(questions),
                    len(questions),
                )
                self._apply_guardian_window_state(state)
                open_warning = None
                if os.name == "nt":
                    try:
                        os.startfile(path)
                    except OSError as exc:
                        LOGGER.exception("Vault is temporarily open but Explorer could not be opened")
                        open_warning = f"Vault is temporarily open, but Explorer could not be opened: {exc}"
                return {
                    "success": True,
                    "guardian": state,
                    "folder": vault.get_vault_info(path),
                    "folders": self.get_folders()["folders"],
                    "activity": f"Temporarily opened {Path(path).name}",
                    "open_warning": open_warning,
                }
        except (OSError, ValueError) as exc:
            return {
                "success": False,
                "guardian": guardian.state("vault_error"),
                "error": str(exc),
                "activity": "Vault operation error; no failed attempt was recorded",
            }

        state = guardian.on_wrong_answer()
        self._apply_guardian_window_state(state)
        return {
            "success": False,
            "guardian": state,
            "remaining": guardian.cooldown_remaining(),
            "activity": "Wrong answer rejected",
        }

    @_trace_api
    def relock_folder(self, folder_path: str) -> dict[str, Any]:
        return self._dispatch_api_action(
            "relock_folder", self._relock_folder_sync, folder_path
        )

    def _relock_folder_sync(self, folder_path: str) -> dict[str, Any]:
        if self.overlay_mode:
            return {"success": False, "error": "Manual re-seal is only available in dashboard mode"}
        path = vault.normalize_path(folder_path)
        try:
            result = vault.relock_folder(path, suppress_overlay_until_exit=True)
            if not result["ok"]:
                return {
                    "success": False,
                    "busy": result["busy"],
                    "error": result.get("error"),
                    "activity": (
                        "A file is still in use; GrimVault will re-seal it when it closes."
                        if result["busy"]
                        else result.get("error", "Could not re-seal the vault.")
                    ),
                }
            folders = self.get_folders()["folders"]
            return {
                "success": True,
                "folder": vault.get_vault_info(path),
                "folders": folders,
                "activity": f"Re-sealed {Path(path).name}",
            }
        except (OSError, ValueError) as exc:
            return {"success": False, "error": str(exc), "activity": "Re-seal failed"}

    @_trace_api
    def permanent_unlock_folder(
        self, folder_path: str, answers: list[str]
    ) -> dict[str, Any]:
        return self._dispatch_api_action(
            "permanent_unlock_folder",
            self._permanent_unlock_folder_sync,
            folder_path,
            answers,
        )

    def _permanent_unlock_folder_sync(
        self, folder_path: str, answers: list[str]
    ) -> dict[str, Any]:
        if self.overlay_mode:
            return {"success": False, "error": "Permanent unlock is only available in dashboard mode"}
        path = vault.normalize_path(folder_path)
        try:
            info = vault.get_vault_info(path)
            if not vault.permanent_unlock_folder(path, answers):
                return {"success": False, "error": "One or more answers were incorrect"}
            open_warning = None
            if os.name == "nt":
                try:
                    os.startfile(path)
                except OSError as exc:
                    open_warning = f"Folder permanently unlocked, but Explorer could not be opened: {exc}"
            folders = self.get_folders()["folders"]
            return {
                "success": True,
                "folder": {**info, "status": "UNLOCKED"},
                "folders": folders,
                "activity": f"Permanently unlocked {Path(path).name}",
                "open_warning": open_warning,
            }
        except (OSError, ValueError) as exc:
            return {"success": False, "error": str(exc), "activity": "Permanent unlock failed"}

    @_trace_api
    def finish_overlay_unlock(
        self, folder_path: str, answers: list[str]
    ) -> dict[str, Any]:
        return self._dispatch_api_action(
            "finish_overlay_unlock",
            self._finish_overlay_unlock_sync,
            folder_path,
            answers,
        )

    def _finish_overlay_unlock_sync(
        self, folder_path: str, answers: list[str]
    ) -> dict[str, Any]:
        if not self.overlay_mode:
            return {"success": False, "error": "Overlay unlock is only available in overlay mode"}
        return self.unlock_folder(folder_path, answers)

    @_trace_api
    def close_overlay(self) -> dict[str, bool]:
        if not self.overlay_mode:
            return {"success": False}
        if self.window is not None:
            self.window.destroy()
        return {"success": True}


def _window_sizes() -> tuple[tuple[int, int], tuple[int, int]]:
    try:
        screen = webview.screens[0]
        screen_width = int(screen.width)
        screen_height = int(screen.height)
    except (AttributeError, IndexError, TypeError, ValueError):
        screen_width, screen_height = 1600, 1000

    normal = (
        min(1280, max(640, screen_width - 80)),
        min(820, max(480, screen_height - 120)),
    )
    expanded = (
        min(1440, max(normal[0], screen_width - 48)),
        min(900, max(normal[1], screen_height - 80)),
    )
    return normal, expanded


def _screen_dimensions() -> tuple[int, int]:
    try:
        screen = webview.screens[0]
        return int(screen.width), int(screen.height)
    except (AttributeError, IndexError, TypeError, ValueError):
        return 1600, 1000


def _overlay_lock_path(normalized_target: str) -> Path:
    """Return the per-vault overlay lock file path stored in persistent state."""
    import hashlib
    key = hashlib.sha256(normalized_target.encode()).hexdigest()[:16]
    lock_dir = STATE_DIR / "overlay_locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    return lock_dir / f"{key}.lock"


def _overlay_pid_running(pid: int) -> bool:
    """Return True if the given PID is an active process on this machine."""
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


def _start_overlay(target: str) -> None:
    overlay_cache = DATA_DIR / "webview_overlay_cache"
    overlay_cache.mkdir(parents=True, exist_ok=True)
    webview.start(
    gui="edgechromium",
    debug=False,
    private_mode=False,
    storage_path=str(overlay_cache),
    )
    
    
    
    normalized_target = vault.normalize_path(target)
    try:
        info = vault.get_vault_info(normalized_target)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not read overlay vault metadata: {exc}") from exc
    if info["status"] != "LOCKED":
        raise SystemExit("Overlay target is not a locked GrimVault vault")

    lock_path = _overlay_lock_path(normalized_target)
    try:
        existing_pid = int(lock_path.read_text(encoding="utf-8").strip())
        if _overlay_pid_running(existing_pid):
            LOGGER.info(
                "[OVERLAY] Overlay already running for %s (pid=%s), skipping",
                normalized_target, existing_pid,
            )
            return
        lock_path.unlink(missing_ok=True)
        LOGGER.info("[OVERLAY] Removed stale overlay lock (pid=%s)", existing_pid)
    except (FileNotFoundError, ValueError, OSError):
        pass

    try:
        lock_path.write_text(str(os.getpid()), encoding="utf-8")
    except OSError as exc:
        LOGGER.warning("[OVERLAY] Could not write overlay lock: %s", exc)

    def _remove_lock() -> None:
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass

    atexit.register(_remove_lock)

    api = GrimVaultAPI(overlay_mode=True, overlay_target=normalized_target)
    api.enable_async_api()

    screen_width, screen_height = _screen_dimensions()
    width, height = 760, 480

    window = webview.create_window(
        "GrimVault Guardian",
        str(UI_DIR / "overlay.html"),
        js_api=api,
        width=width,
        height=height,
        x=max(0, screen_width - width - 24),
        y=max(16, (screen_height - height) // 2),
        resizable=False,
        frameless=True,
        transparent=False,
        background_color="#0b0d14",
        on_top=True,
    )
    api.window = window

    def _push_initial_state(*_args: Any) -> None:
        try:
            state_payload = api.get_overlay_state()
            payload_json = json.dumps(state_payload)
            window.evaluate_js(f"window.__grimvaultInitialState = {payload_json};")
            window.evaluate_js("window.__grimvaultReady && window.__grimvaultReady();")
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("[OVERLAY] Could not push initial state: %s", exc)

    try:
        window.events.closed += _on_closed
    except AttributeError:
        pass

    overlay_cache = DATA_DIR / "webview_overlay_cache"
    overlay_cache.mkdir(parents=True, exist_ok=True)
    webview.start(
        gui="edgechromium",
        debug=False,
        private_mode=False,
        storage_path=str(overlay_cache),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="GrimVault local vault")
    parser.add_argument("--target", help="Open the Interrogation Gate for a vault")
    parser.add_argument(
        "--overlay",
        action="store_true",
        help="Show the floating guardian overlay for a registered locked vault",
    )
    args, _unknown = parser.parse_known_args()

    if args.overlay:
        if not args.target:
            parser.error("--overlay requires --target")
        _start_overlay(args.target)
        return

    api = GrimVaultAPI()
    api.enable_async_api()
    api.normal_window_size, api.expanded_window_size = _window_sizes()
    window = webview.create_window(
        "GrimVault",
        str(UI_DIR / "index.html"),
        js_api=api,
        width=api.normal_window_size[0],
        height=api.normal_window_size[1],
        resizable=True,
        background_color="#09090b",
        transparent=False,
        frameless=False,
    )
    api.window = window
    window.events.maximized += lambda *_args: setattr(api, "_window_maximized", True)
    window.events.restored += lambda *_args: setattr(api, "_window_maximized", False)
    api.get_folders()

    target_json = json.dumps(args.target) if args.target else "null"
    if args.target:
        def open_target(*_args: Any) -> None:
            window.evaluate_js(f"openTarget({target_json})")

        window.events.loaded += open_target

    watcher_proc: subprocess.Popen | None = None
    watcher_path = PROJECT_DIR / "watcher.py"
    if os.name == "nt" and (IS_FROZEN or watcher_path.is_file()):
        try:
            watcher_cmd = (
                [sys.executable, "--watcher"]
                if IS_FROZEN
                else [sys.executable, str(watcher_path)]
            )
            watcher_proc = subprocess.Popen(
                watcher_cmd,
                cwd=str(STATE_DIR),
                close_fds=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            LOGGER.info("[WATCHER] Launched watcher subprocess (pid=%s)", watcher_proc.pid)
        except OSError as exc:
            LOGGER.warning("[WATCHER] Could not launch watcher subprocess: %s", exc)

    def _terminate_watcher() -> None:
        if watcher_proc is not None and watcher_proc.poll() is None:
            watcher_proc.terminate()
            try:
                watcher_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                watcher_proc.kill()

    if watcher_proc is not None:
        atexit.register(_terminate_watcher)
        try:
            window.events.closed += lambda *_: _terminate_watcher()
        except AttributeError:
            pass

    main_cache = DATA_DIR / "webview_main_cache"
    main_cache.mkdir(parents=True, exist_ok=True)
    webview.start(
        gui="edgechromium",
        debug=False,
        private_mode=False,
        storage_path=str(main_cache),
    )





if __name__ == "__main__":
    if "--watcher" in sys.argv:
        sys.argv = [arg for arg in sys.argv if arg != "--watcher"]
        import runpy
        runpy.run_module("watcher", run_name="__main__")
        sys.exit(0)
    main()