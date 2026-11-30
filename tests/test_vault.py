import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import given, settings, strategies as st

import vault
import folder_skin


@pytest.fixture(autouse=True)
def isolate_vault_metadata(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(vault, "META_DIR", tmp_path / "vault_metadata")
    monkeypatch.setattr(vault, "_apply_folder_acl", lambda _folder: [])
    monkeypatch.setattr(vault, "_remove_folder_acl", lambda _folder: [])


@given(st.binary(max_size=4096))
@settings(deadline=None, max_examples=30)
def test_lock_unlock_preserves_file_bytes(data: bytes):
    with TemporaryDirectory() as temp:
        folder = Path(temp) / "vault"
        folder.mkdir()
        source = folder / "payload.bin"
        source.write_bytes(data)

        vault.lock_folder(
            folder,
            "LOW",
            ["midnight"],
            ["What wakes at midnight?"],
        )

        assert not source.exists()
        assert source.with_name("payload.bin.crypt").exists()
        assert (folder / folder_skin.MARKER_NAME).is_file()
        if os.name == "nt":
            desktop_ini = folder / folder_skin.DESKTOP_INI
            assert desktop_ini.is_file()
            assert str(folder_skin.icon_path_for("LOW")) in desktop_ini.read_text(encoding="utf-16")
        assert vault.unlock_folder(folder, ["MIDNIGHT"]) is True
        assert source.read_bytes() == data
        assert not (folder / folder_skin.MARKER_NAME).exists()
        if os.name == "nt":
            assert not (folder / folder_skin.DESKTOP_INI).exists()


@given(
    st.binary(min_size=1, max_size=4096),
    st.text(min_size=1, max_size=40).filter(str.strip),
)
@settings(deadline=None, max_examples=30)
def test_wrong_answer_never_unlocks(data: bytes, wrong: str):
    with TemporaryDirectory() as temp:
        folder = Path(temp) / "wrong-vault"
        folder.mkdir()
        source = folder / "secret.txt"
        source.write_bytes(data)
        vault.lock_folder(
            folder,
            "MEDIUM",
            ["Correct Answer", "Second Secret"],
            ["First question?", "Second question?"],
        )

        wrong = wrong.strip()
        if wrong.casefold() == "correct answer":
            wrong = "definitely wrong"

        assert vault.unlock_folder(folder, [wrong, "Second Secret"]) is False
        assert source.with_name("secret.txt.crypt").exists()
        assert source.exists() is False


def test_answer_metadata_contains_only_hashes(tmp_path: Path):
    folder = tmp_path / "meta-vault"
    folder.mkdir()
    vault.lock_folder(
        folder,
        "CRITICAL",
        ["A secret phrase"],
        ["What is the phrase?"],
    )

    meta_path = vault._metadata_path(folder)
    assert meta_path.is_file()
    assert not (folder / vault.META_FILE).exists()
    meta = meta_path.read_text(encoding="utf-8")
    assert "A secret phrase" not in meta
    assert '"answer_hash"' in meta
    assert '"salt"' in meta


def test_custom_questions_and_answers_are_saved_and_unlock(tmp_path: Path):
    folder = tmp_path / "custom-vault"
    folder.mkdir()
    source = folder / "letter.txt"
    source.write_text("A harmless sample letter.", encoding="utf-8")
    questions = ["What was your first toy?", "Name the moonlit garden."]
    answers = ["Wooden fox", "Silver rose"]

    vault.lock_folder(folder, "MEDIUM", answers, questions)

    metadata = vault._read_meta(folder)
    assert metadata["questions"] == questions
    assert all(record["answer_hash"] for record in metadata["answers"])
    assert "Wooden fox" not in vault._metadata_path(folder).read_text(encoding="utf-8")
    assert vault.unlock_folder(folder, ["Wrong answer", answers[1]]) is False
    assert source.with_name("letter.txt.crypt").exists()
    assert vault.unlock_folder(folder, answers) is True
    assert source.read_text(encoding="utf-8") == "A harmless sample letter."


def test_custom_answer_steps_verify_individually_without_unlocking(tmp_path: Path):
    folder = tmp_path / "answer-step-vault"
    folder.mkdir()
    source = folder / "secret.txt"
    source.write_text("still encrypted until complete", encoding="utf-8")
    answers = ["Wooden fox", "Silver rose"]
    vault.lock_folder(
        folder,
        "MEDIUM",
        answers,
        ["What was your first toy?", "Name the moonlit garden."],
    )

    assert vault.verify_answer_for_step(folder, answers[0], 0) is True
    assert vault.verify_answer_for_step(folder, "Wrong answer", 0) is False
    assert vault.verify_answer_for_step(folder, answers[1], 1) is True
    with pytest.raises(ValueError, match="outside the configured range"):
        vault.verify_answer_for_step(folder, answers[1], 2)
    assert source.with_name("secret.txt.crypt").is_file()
    assert not source.exists()


def test_sample_vault_clone_gets_icon_and_unlocks(tmp_path: Path):
    sample_folder = Path(__file__).resolve().parents[1] / "sample_vault"
    folder = tmp_path / "sample_vault"
    shutil.copytree(sample_folder, folder)
    sample_file_count = sum(path.is_file() for path in folder.rglob("*"))
    answers = ["lantern"]

    vault.lock_folder(folder, "LOW", answers, ["What lights the path?"])

    assert len(list(folder.rglob("*.crypt"))) == sample_file_count
    assert (folder / folder_skin.MARKER_NAME).is_file()
    assert folder_skin.icon_path_for("LOW").is_file()
    if os.name == "nt":
        desktop_ini = folder / folder_skin.DESKTOP_INI
        assert desktop_ini.is_file()
        assert "IconResource=" in desktop_ini.read_text(encoding="utf-16")
        from ctypes import windll

        assert windll.kernel32.GetFileAttributesW(str(folder)) & 0x4
        assert windll.kernel32.GetFileAttributesW(str(desktop_ini)) & 0x6 == 0x6

    assert vault.unlock_folder(folder, answers) is True
    assert (folder / "keep_me.txt").is_file()
    assert not (folder / folder_skin.MARKER_NAME).exists()


def test_temporary_unlock_relock_preserves_metadata_and_file_contents(tmp_path: Path):
    folder = tmp_path / "temporary-vault"
    folder.mkdir()
    source = folder / "letter.txt"
    original = "A one-time visit to the haunted archive."
    source.write_text(original, encoding="utf-8")
    answers = ["silver key"]
    questions = ["What opens the archive?"]

    locked_meta = vault.lock_folder(folder, "LOW", answers, questions)
    metadata_path = vault._metadata_path(folder)
    original_hashes = locked_meta["answers"]
    assert vault.get_vault_info(folder)["status"] == "LOCKED"

    assert vault.temp_unlock_folder(folder, answers) is True
    assert source.read_text(encoding="utf-8") == original
    assert not source.with_name("letter.txt.crypt").exists()
    temporary_meta = vault._read_meta(folder)
    assert temporary_meta["status"] == "temp_unlocked"
    assert temporary_meta["importance"] == "LOW"
    assert temporary_meta["questions"] == questions
    assert temporary_meta["answers"] == original_hashes
    assert metadata_path.is_file()
    assert not (folder / vault.META_FILE).exists()

    result = vault.relock_folder(folder)

    assert result == {"ok": True, "busy": False}
    assert not source.exists()
    assert source.with_name("letter.txt.crypt").is_file()
    assert vault.get_vault_info(folder)["status"] == "LOCKED"
    relocked_meta = vault._read_meta(folder)
    assert relocked_meta["importance"] == "LOW"
    assert relocked_meta["questions"] == questions
    assert relocked_meta["answers"] == original_hashes
    assert (folder / folder_skin.MARKER_NAME).is_file()


def test_busy_file_leaves_temporary_vault_readable_and_retryable(
    tmp_path: Path, monkeypatch
):
    folder = tmp_path / "busy-vault"
    folder.mkdir()
    source = folder / "open-document.txt"
    source.write_text("still in use", encoding="utf-8")
    vault.lock_folder(folder, "LOW", ["answer"], ["Question?"])
    assert vault.temp_unlock_folder(folder, ["answer"]) is True

    def report_busy(_files):
        raise PermissionError("sharing violation")

    monkeypatch.setattr(vault, "_check_files_available", report_busy)
    result = vault.relock_folder(folder)

    assert result == {"ok": False, "busy": True}
    assert source.read_text(encoding="utf-8") == "still in use"
    assert not source.with_name("open-document.txt.crypt").exists()
    assert vault.get_vault_info(folder)["status"] == "TEMP_OPEN"
