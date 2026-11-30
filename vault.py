"""CryptKeeper vault operations.

Answer hashes are deterministic for a stored per-vault salt. Plaintext answers
are never written to metadata. Decryption is only performed after verification
has passed in the application layer.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import os
import logging
import subprocess
import threading
import time
import ctypes
import getpass
import copy
from pathlib import Path
from typing import Callable, Iterable

from cryptography.fernet import Fernet, InvalidToken

import folder_skin


META_FILE = "vault_meta.json"
META_DIR = Path(__file__).resolve().parent / "vault_metadata"
LOGGER = logging.getLogger("cryptkeeper.vault")
_META_LOCK = threading.RLock()
_META_CACHE: dict[str, tuple[int, int, dict]] = {}
_VAULT_PATHS_CACHE: dict[str, tuple[int, list[str]]] = {}
_TEMP_KEYS: dict[str, bytes] = {}
_TEMP_KEYS_LOCK = threading.Lock()


def normalize_path(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def normalize_answer(answer: str) -> str:
    return answer.strip().casefold()


def make_salt() -> str:
    return secrets.token_hex(16)


def hash_answer(answer: str, salt: str) -> str:
    normalized = normalize_answer(answer).encode("utf-8")
    return hashlib.sha256(salt.encode("ascii") + b"\0" + normalized).hexdigest()


def create_answer_hashes(answers: Iterable[str]) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for answer in answers:
        salt = make_salt()
        records.append({"salt": salt, "answer_hash": hash_answer(answer, salt)})
    return records


def verify_answer(provided: str, record: dict[str, str]) -> bool:
    return secrets.compare_digest(
        record["answer_hash"],
        hash_answer(provided, record["salt"]),
    )


def verify_answer_for_step(folder: str | Path, provided: str, step: int) -> bool:
    records = _read_meta(folder).get("answers", [])
    if not isinstance(records, list) or not 0 <= step < len(records):
        raise ValueError("Security question step is outside the configured range")
    record = records[step]
    if (
        not isinstance(record, dict)
        or not isinstance(record.get("answer_hash"), str)
        or not isinstance(record.get("salt"), str)
    ):
        raise ValueError("Security answer metadata is invalid")
    return verify_answer(provided, record)


def derive_fernet_key(answers: Iterable[str], salt: str) -> bytes:
    material = "\0".join(normalize_answer(answer) for answer in answers).encode("utf-8")
    digest = hashlib.sha256(salt.encode("ascii") + b"\0" + material).digest()
    return base64.urlsafe_b64encode(digest)


def verify_answers(provided: Iterable[str], records: Iterable[dict[str, str]]) -> bool:
    provided_list = list(provided)
    record_list = list(records)
    if len(provided_list) != len(record_list):
        return False
    return all(verify_answer(answer, record) for answer, record in zip(provided_list, record_list))


def _read_meta(folder: str | Path) -> dict:
    normalized = normalize_path(folder)
    meta_path = _metadata_path(normalized)
    with _META_LOCK:
        if meta_path.is_file():
            stat = meta_path.stat()
            cached = _META_CACHE.get(normalized)
            if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
                return copy.deepcopy(cached[2])
            with meta_path.open("r", encoding="utf-8") as handle:
                metadata = json.load(handle)
        else:
            legacy_path = Path(normalized) / META_FILE
            if not legacy_path.is_file():
                raise FileNotFoundError(f"Vault metadata not found: {meta_path}")
            with legacy_path.open("r", encoding="utf-8") as handle:
                metadata = json.load(handle)
            metadata["folder_path"] = normalized
            _write_meta(normalized, metadata)
            legacy_path.unlink()
    metadata.setdefault("folder_path", normalized)
    if meta_path.is_file():
        stat = meta_path.stat()
        _META_CACHE[normalized] = (
            stat.st_mtime_ns,
            stat.st_size,
            copy.deepcopy(metadata),
        )
    return metadata


def _write_meta(folder: str | Path, meta: dict) -> None:
    normalized = normalize_path(folder)
    path = _metadata_path(normalized)
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = dict(meta)
    metadata["folder_path"] = normalized
    temporary = path.with_suffix(".json.tmp")
    with _META_LOCK:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(metadata, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
        stat = path.stat()
        _META_CACHE[normalized] = (
            stat.st_mtime_ns,
            stat.st_size,
            copy.deepcopy(metadata),
        )
        root = str(Path(META_DIR))
        root_stat = Path(META_DIR).stat()
        cached_paths = _VAULT_PATHS_CACHE.get(root)
        if cached_paths:
            paths = set(cached_paths[1])
            paths.add(normalized)
            _VAULT_PATHS_CACHE[root] = (root_stat.st_mtime_ns, sorted(paths))


def _metadata_path(folder: str | Path) -> Path:
    normalized = normalize_path(folder)
    key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return Path(META_DIR) / key / META_FILE


def has_vault_metadata(folder: str | Path) -> bool:
    normalized = normalize_path(folder)
    return _metadata_path(normalized).is_file() or (
        Path(normalized) / META_FILE
    ).is_file()


def _delete_meta(folder: str | Path) -> None:
    path = _metadata_path(folder)
    with _META_LOCK:
        path.unlink(missing_ok=True)
        _META_CACHE.pop(normalize_path(folder), None)
        try:
            path.parent.rmdir()
        except OSError:
            pass
        root = Path(META_DIR)
        root_key = str(root)
        cached_paths = _VAULT_PATHS_CACHE.get(root_key)
        if cached_paths:
            paths = [candidate for candidate in cached_paths[1] if candidate != normalize_path(folder)]
            try:
                root_mtime = root.stat().st_mtime_ns
            except OSError:
                root_mtime = 0
            _VAULT_PATHS_CACHE[root_key] = (root_mtime, paths)


def list_vault_paths() -> list[str]:
    root = Path(META_DIR)
    if not root.is_dir():
        return []
    root_key = str(root)
    root_mtime = root.stat().st_mtime_ns
    cached = _VAULT_PATHS_CACHE.get(root_key)
    if cached and cached[0] == root_mtime:
        return list(cached[1])

    paths = []
    for metadata_path in root.glob(f"*/{META_FILE}"):
        try:
            with metadata_path.open("r", encoding="utf-8") as handle:
                metadata = json.load(handle)
            folder_path = metadata.get("folder_path")
            if isinstance(folder_path, str) and folder_path:
                paths.append(normalize_path(folder_path))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            LOGGER.warning("Could not read vault metadata %s: %s", metadata_path, exc)
    normalized_paths = sorted(set(paths))
    _VAULT_PATHS_CACHE[root_key] = (root_mtime, normalized_paths)
    return list(normalized_paths)


def _run_icacls(
    folder: str | Path, arguments: Callable[[str], list[str]]
) -> list[str]:
    if os.name != "nt":
        return []
    principal = os.environ.get("USERNAME") or getpass.getuser()
    command = ["icacls", normalize_path(folder), *arguments(principal)]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        warning = f"Windows ACL update failed; Fernet encryption remains active: {exc}"
        LOGGER.warning("%s", warning)
        return [warning]
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip()
        warning = (
            "Windows ACL update failed; Fernet encryption remains active: "
            f"{detail or f'icacls exited with code {completed.returncode}'}"
        )
        LOGGER.warning("%s", warning)
        return [warning]
    return []


def _apply_folder_acl(folder: str | Path) -> list[str]:
    return _run_icacls(
        folder,
        lambda principal: ["/deny", f"{principal}:(OI)(CI)(R,RX)"],
    )


def _remove_folder_acl(folder: str | Path) -> list[str]:
    return _run_icacls(folder, lambda principal: ["/remove:d", principal])


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _dpapi_transform(data: bytes, protect: bool) -> bytes:
    if os.name != "nt":
        raise OSError("Windows DPAPI is unavailable")
    source_buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = _DataBlob(len(data), source_buffer)
    result = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    blob_pointer = ctypes.POINTER(_DataBlob)
    if protect:
        function = crypt32.CryptProtectData
        function.argtypes = [
            blob_pointer,
            ctypes.c_wchar_p,
            blob_pointer,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            blob_pointer,
        ]
        succeeded = function(
            ctypes.byref(source),
            "CryptKeeper temporary relock key",
            None,
            None,
            None,
            1,
            ctypes.byref(result),
        )
    else:
        description = ctypes.c_wchar_p()
        function = crypt32.CryptUnprotectData
        function.argtypes = [
            blob_pointer,
            ctypes.POINTER(ctypes.c_wchar_p),
            blob_pointer,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            blob_pointer,
        ]
        succeeded = function(
            ctypes.byref(source),
            ctypes.byref(description),
            None,
            None,
            None,
            1,
            ctypes.byref(result),
        )
        if description:
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree(description)
    if not succeeded:
        raise OSError(ctypes.get_last_error(), "Windows DPAPI operation failed")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree(result.pbData)


def _remember_relock_key(folder: str | Path, key: bytes) -> str | None:
    normalized = normalize_path(folder)
    if os.name == "nt":
        return base64.b64encode(_dpapi_transform(key, True)).decode("ascii")
    with _TEMP_KEYS_LOCK:
        _TEMP_KEYS[normalized] = key
    return None


def _load_relock_key(folder: str | Path, meta: dict) -> bytes:
    wrapped_key = meta.get("wrapped_relock_key")
    if isinstance(wrapped_key, str):
        encrypted = base64.b64decode(wrapped_key, validate=True)
        return _dpapi_transform(encrypted, False)
    with _TEMP_KEYS_LOCK:
        key = _TEMP_KEYS.get(normalize_path(folder))
    if key is None:
        raise ValueError("Temporary relock key is unavailable")
    return key


def _is_busy_error(error: OSError) -> bool:
    return isinstance(error, PermissionError) or getattr(error, "winerror", None) in {
        32,
        33,
    }


def _check_files_available(files: Iterable[Path]) -> None:
    if os.name != "nt":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    invalid_handle = ctypes.c_void_p(-1).value
    for path in files:
        handle = kernel32.CreateFileW(
            str(path),
            0x80000000,
            0,
            None,
            3,
            0x80,
            None,
        )
        if handle == invalid_handle:
            error = ctypes.get_last_error()
            raise PermissionError(error, f"File is in use or inaccessible: {path}")
        kernel32.CloseHandle(handle)


def _encrypt_plaintext_files(
    folder_path: Path, cipher: Fernet
) -> int:
    excluded = {META_FILE, folder_skin.DESKTOP_INI, folder_skin.MARKER_NAME}
    sources = [
        path
        for path in sorted(folder_path.rglob("*"))
        if path.is_file()
        and path.name not in excluded
    ]
    _check_files_available(sources)

    entries: list[tuple[Path, Path, Path, bytes]] = []
    removed: list[tuple[Path, Path, Path, bytes]] = []
    installed: list[tuple[Path, Path, Path, bytes]] = []
    try:
        for source in sources:
            destination = source.with_name(source.name + ".crypt")
            temporary = destination.with_name(destination.name + ".cktmp")
            if destination.exists() or temporary.exists():
                raise FileExistsError(f"Encrypted file already exists: {destination.name}")
            plaintext = source.read_bytes()
            with temporary.open("xb") as handle:
                handle.write(cipher.encrypt(plaintext))
            entries.append((source, destination, temporary, plaintext))

        for entry in entries:
            entry[0].unlink()
            removed.append(entry)
        for entry in entries:
            entry[2].replace(entry[1])
            installed.append(entry)
        return len(entries)
    except Exception as original:
        rollback_errors: list[str] = []
        for _, destination, _, _ in reversed(installed):
            try:
                destination.unlink(missing_ok=True)
            except OSError as exc:
                rollback_errors.append(f"Could not remove {destination.name}: {exc}")
        for source, _, _, plaintext in reversed(removed):
            try:
                if not source.exists():
                    source.write_bytes(plaintext)
            except OSError as exc:
                rollback_errors.append(f"Could not restore {source.name}: {exc}")
        for _, _, temporary, _ in entries:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as exc:
                rollback_errors.append(f"Could not remove temporary file {temporary.name}: {exc}")
        if rollback_errors:
            raise RuntimeError(
                f"File encryption failed: {original}; rollback incomplete: "
                f"{'; '.join(rollback_errors)}"
            ) from original
        raise


def _decrypt_encrypted_files(folder_path: Path, cipher: Fernet) -> int:
    encrypted_files = sorted(folder_path.rglob("*.crypt"))
    _check_files_available(encrypted_files)
    entries: list[tuple[Path, Path, Path, bytes, bytes]] = []
    removed: list[tuple[Path, Path, Path, bytes, bytes]] = []
    installed: list[tuple[Path, Path, Path, bytes, bytes]] = []
    try:
        for encrypted in encrypted_files:
            destination = encrypted.with_suffix("")
            temporary = destination.with_name(destination.name + ".cktmp")
            if destination.exists() or temporary.exists():
                raise FileExistsError(f"Plaintext file already exists: {destination.name}")
            ciphertext = encrypted.read_bytes()
            plaintext = cipher.decrypt(ciphertext)
            with temporary.open("xb") as handle:
                handle.write(plaintext)
            entries.append((encrypted, destination, temporary, ciphertext, plaintext))

        for entry in entries:
            entry[0].unlink()
            removed.append(entry)
        for entry in entries:
            entry[2].replace(entry[1])
            installed.append(entry)
        return len(entries)
    except InvalidToken:
        for _, _, temporary, _, _ in entries:
            temporary.unlink(missing_ok=True)
        raise
    except Exception as original:
        rollback_errors: list[str] = []
        for _, destination, _, _, _ in reversed(installed):
            try:
                destination.unlink(missing_ok=True)
            except OSError as exc:
                rollback_errors.append(f"Could not remove {destination.name}: {exc}")
        for encrypted, _, _, ciphertext, _ in reversed(removed):
            try:
                if not encrypted.exists():
                    encrypted.write_bytes(ciphertext)
            except OSError as exc:
                rollback_errors.append(f"Could not restore {encrypted.name}: {exc}")
        for _, _, temporary, _, _ in entries:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as exc:
                rollback_errors.append(f"Could not remove temporary file {temporary.name}: {exc}")
        if rollback_errors:
            raise RuntimeError(
                f"File decryption failed: {original}; rollback incomplete: "
                f"{'; '.join(rollback_errors)}"
            ) from original
        raise


def lock_folder(folder: str | Path, importance: str, answers: list[str],
                questions: list[str]) -> dict:
    folder_path = Path(normalize_path(folder))
    if not folder_path.is_dir():
        raise NotADirectoryError(folder_path)
    if len(answers) != len(questions):
        raise ValueError("Each security question must have one answer")
    if not answers or any(not normalize_answer(answer) for answer in answers):
        raise ValueError("Answers cannot be empty")
    if any(not question.strip() for question in questions):
        raise ValueError("Questions cannot be empty")

    importance = importance.upper()
    valid = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    if importance not in valid:
        raise ValueError("Invalid importance")

    if _metadata_path(folder_path).exists() or (folder_path / META_FILE).exists():
        raise ValueError("Folder is already a vault")
    if (folder_path / folder_skin.DESKTOP_INI).exists():
        raise ValueError("Folder already has desktop.ini; preserve or remove it before sealing")
    if (folder_path / folder_skin.MARKER_NAME).exists():
        raise ValueError(
            f"Folder already contains {folder_skin.MARKER_NAME}; rename it before sealing"
        )

    sources = [
        path for path in sorted(folder_path.rglob("*"))
        if path.is_file() and path.name != META_FILE
    ]
    if any(path.suffix.casefold() == ".crypt" for path in sources):
        raise ValueError(
            "Folder contains .crypt files but has no vault metadata. "
            "They cannot be safely recovered without the original vault_meta.json; "
            "restore that metadata from backup before retrying."
        )
    collisions = [
        path.with_name(path.name + ".crypt")
        for path in sources
        if path.with_name(path.name + ".crypt").exists()
    ]
    if collisions:
        raise ValueError(f"Encrypted file already exists: {collisions[0].name}")

    key_salt = make_salt()
    key = derive_fernet_key(answers, key_salt)
    cipher = Fernet(key)
    created: list[tuple[Path, Path]] = []
    skin_started = False
    acl_applied = False
    try:
        for source in sources:
            destination = source.with_name(source.name + ".crypt")
            with destination.open("xb") as handle:
                created.append((source, destination))
                handle.write(cipher.encrypt(source.read_bytes()))
            source.unlink()

        meta = {
            "vault": "CryptKeeper",
            "status": "locked",
            "importance": importance,
            "questions": [question.strip() for question in questions],
            "answers": create_answer_hashes(answers),
            "key_salt": key_salt,
            "encrypted_files": len(created),
        }
        _write_meta(folder_path, meta)
        skin_started = True
        folder_skin.apply_folder_skin(folder_path, importance)
        acl_warnings = _apply_folder_acl(folder_path)
        if acl_warnings:
            meta["acl_enforced"] = False
            meta["acl_warnings"] = acl_warnings
            _write_meta(folder_path, meta)
        else:
            meta["acl_enforced"] = os.name == "nt"
            acl_applied = meta["acl_enforced"]
            _write_meta(folder_path, meta)
        return meta
    except Exception as original:
        rollback_errors: list[str] = []
        if acl_applied:
            rollback_errors.extend(_remove_folder_acl(folder_path))
        if skin_started:
            rollback_errors.extend(folder_skin.remove_folder_skin(folder_path))
        for source, destination in reversed(created):
            try:
                if not source.exists() and destination.exists():
                    source.write_bytes(cipher.decrypt(destination.read_bytes()))
                if destination.exists():
                    destination.unlink()
            except OSError as exc:
                rollback_errors.append(f"Could not restore {source.name}: {exc}")
        if not rollback_errors:
            try:
                _delete_meta(folder_path)
            except OSError as exc:
                rollback_errors.append(f"Could not remove vault metadata: {exc}")
        if rollback_errors:
            raise RuntimeError(
                f"Lock failed: {original}; rollback incomplete: "
                f"{'; '.join(rollback_errors)}"
            ) from original
        raise


def temp_unlock_folder(folder: str | Path, provided_answers: list[str]) -> bool:
    folder_path = Path(normalize_path(folder))
    meta = _read_meta(folder_path)
    if meta.get("status") == "temp_unlocked":
        return verify_answers(provided_answers, meta.get("answers", []))
    if meta.get("status", "locked").casefold() != "locked":
        raise ValueError("Vault is not in a locked state")
    if not verify_answers(provided_answers, meta.get("answers", [])):
        return False

    key_salt = meta.get("key_salt")
    if not isinstance(key_salt, str):
        raise ValueError("Vault encryption key derivation salt is missing")
    key = derive_fernet_key(provided_answers, key_salt)
    cipher = Fernet(key)
    wrapped_key = _remember_relock_key(folder_path, key)
    acl_warnings = _remove_folder_acl(folder_path)
    if meta.get("acl_enforced") and acl_warnings:
        with _TEMP_KEYS_LOCK:
            _TEMP_KEYS.pop(normalize_path(folder_path), None)
        raise OSError("; ".join(acl_warnings))

    try:
        decrypted_files = _decrypt_encrypted_files(folder_path, cipher)
    except InvalidToken as exc:
        with _TEMP_KEYS_LOCK:
            _TEMP_KEYS.pop(normalize_path(folder_path), None)
        if meta.get("acl_enforced"):
            _apply_folder_acl(folder_path)
        raise ValueError("Vault ciphertext could not be authenticated") from exc
    except Exception:
        with _TEMP_KEYS_LOCK:
            _TEMP_KEYS.pop(normalize_path(folder_path), None)
        if meta.get("acl_enforced"):
            _apply_folder_acl(folder_path)
        raise

    skin_warnings = folder_skin.remove_folder_skin(folder_path)
    updated = dict(meta)
    updated["status"] = "temp_unlocked"
    updated["temp_unlocked_at"] = time.time()
    updated["encrypted_files"] = 0
    updated["decrypted_files"] = decrypted_files
    updated["acl_enforced"] = False
    if wrapped_key:
        updated["wrapped_relock_key"] = wrapped_key
    if skin_warnings:
        updated["skin_cleanup_warnings"] = skin_warnings
    else:
        updated.pop("skin_cleanup_warnings", None)
    if acl_warnings:
        updated["acl_warnings"] = acl_warnings
    try:
        _write_meta(folder_path, updated)
    except Exception:
        with _TEMP_KEYS_LOCK:
            _TEMP_KEYS.pop(normalize_path(folder_path), None)
        folder_skin.apply_folder_skin(folder_path, meta["importance"])
        _encrypt_plaintext_files(folder_path, cipher)
        if meta.get("acl_enforced"):
            _apply_folder_acl(folder_path)
        raise
    return True


def relock_folder(
    folder: str | Path, suppress_overlay_until_exit: bool = False
) -> dict[str, bool | str]:
    folder_path = Path(normalize_path(folder))
    try:
        meta = _read_meta(folder_path)
        if meta.get("status", "locked").casefold() == "locked":
            return {"ok": True, "busy": False}
        if meta.get("status", "").casefold() != "temp_unlocked":
            return {"ok": False, "busy": False, "error": "Vault is not temporarily unlocked"}

        key = _load_relock_key(folder_path, meta)
        cipher = Fernet(key)
        folder_skin.apply_folder_skin(folder_path, meta["importance"])
        try:
            encrypted_files = _encrypt_plaintext_files(folder_path, cipher)
        except OSError as exc:
            folder_skin.remove_folder_skin(folder_path)
            if _is_busy_error(exc):
                return {"ok": False, "busy": True}
            raise

        updated = dict(meta)
        updated["status"] = "locked"
        updated.pop("temp_unlocked_at", None)
        updated["encrypted_files"] = encrypted_files
        updated["decrypted_files"] = 0
        updated.pop("wrapped_relock_key", None)
        updated.pop("skin_cleanup_warnings", None)
        if suppress_overlay_until_exit:
            updated["suppress_overlay_until_exit"] = True
        else:
            updated.pop("suppress_overlay_until_exit", None)
        try:
            _write_meta(folder_path, updated)
        except Exception:
            _decrypt_encrypted_files(folder_path, cipher)
            folder_skin.remove_folder_skin(folder_path)
            raise

        acl_warnings = _apply_folder_acl(folder_path)
        updated["acl_enforced"] = os.name == "nt" and not acl_warnings
        if acl_warnings:
            updated["acl_warnings"] = acl_warnings
        else:
            updated.pop("acl_warnings", None)
        try:
            _write_meta(folder_path, updated)
        except Exception:
            _remove_folder_acl(folder_path)
            raise
        with _TEMP_KEYS_LOCK:
            _TEMP_KEYS.pop(normalize_path(folder_path), None)
        return {"ok": True, "busy": False}
    except OSError as exc:
        if _is_busy_error(exc):
            return {"ok": False, "busy": True}
        return {"ok": False, "busy": False, "error": str(exc)}
    except (ValueError, InvalidToken) as exc:
        return {"ok": False, "busy": False, "error": str(exc)}


def clear_overlay_suppression(folder: str | Path) -> None:
    meta = _read_meta(folder)
    if meta.pop("suppress_overlay_until_exit", None) is not None:
        _write_meta(folder, meta)


def permanent_unlock_folder(
    folder: str | Path, provided_answers: list[str]
) -> bool:
    folder_path = Path(normalize_path(folder))
    if not has_vault_metadata(folder_path):
        return False
    meta = _read_meta(folder_path)
    if meta.get("status", "locked").casefold() == "temp_unlocked":
        if not verify_answers(provided_answers, meta.get("answers", [])):
            return False
        acl_warnings = _remove_folder_acl(folder_path)
        if meta.get("acl_enforced") and acl_warnings:
            raise OSError("; ".join(acl_warnings))
        skin_warnings = folder_skin.remove_folder_skin(folder_path)
        if skin_warnings:
            meta["skin_cleanup_warnings"] = skin_warnings
    elif meta.get("status", "locked").casefold() == "locked":
        if not verify_answers(provided_answers, meta.get("answers", [])):
            return False
        acl_warnings = _remove_folder_acl(folder_path)
        if meta.get("acl_enforced") and acl_warnings:
            raise OSError("; ".join(acl_warnings))
        key_salt = meta.get("key_salt")
        if not isinstance(key_salt, str):
            raise ValueError("Vault encryption key derivation salt is missing")
        cipher = Fernet(derive_fernet_key(provided_answers, key_salt))
        try:
            _decrypt_encrypted_files(folder_path, cipher)
        except Exception:
            if meta.get("acl_enforced"):
                _apply_folder_acl(folder_path)
            raise
        skin_warnings = folder_skin.remove_folder_skin(folder_path)
        if skin_warnings:
            meta["skin_cleanup_warnings"] = skin_warnings
    elif meta.get("status", "locked").casefold() == "unlocked":
        if not verify_answers(provided_answers, meta.get("answers", [])):
            return False
    else:
        raise ValueError("Vault is not in a locked or temporarily unlocked state")

    _delete_meta(folder_path)
    with _TEMP_KEYS_LOCK:
        _TEMP_KEYS.pop(normalize_path(folder_path), None)
    return True


def unlock_folder(folder: str | Path, provided_answers: list[str]) -> bool:
    """Compatibility API for a permanent unlock."""
    return permanent_unlock_folder(folder, provided_answers)


def get_vault_info(folder: str | Path) -> dict:
    folder_path = Path(normalize_path(folder))
    meta = _read_meta(folder_path)
    stored_status = str(meta.get("status", "locked")).casefold()
    status = {
        "locked": "LOCKED",
        "temp_unlocked": "TEMP_OPEN",
        "unlocked": "UNLOCKED",
    }.get(stored_status, "LOCKED")
    return {
        "path": normalize_path(folder_path),
        "name": folder_path.name,
        "status": status,
        "importance": meta.get("importance", "LOW"),
        "questions": meta.get("questions", []),
        "encrypted_files": meta.get("encrypted_files", 0),
        "skin_cleanup_warnings": meta.get("skin_cleanup_warnings", []),
        "temp_unlocked_at": meta.get("temp_unlocked_at"),
        "suppress_overlay_until_exit": bool(
            meta.get("suppress_overlay_until_exit", False)
        ),
    }
