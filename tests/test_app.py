import json
import shutil
import sys
import time
from types import SimpleNamespace
from pathlib import Path

import app
import vault
import pytest


@pytest.fixture(autouse=True)
def isolate_vault_metadata(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(vault, "META_DIR", tmp_path / "vault_metadata")
    monkeypatch.setattr(vault, "_apply_folder_acl", lambda _folder: [])
    monkeypatch.setattr(vault, "_remove_folder_acl", lambda _folder: [])


def test_lock_response_updates_sidebar_and_unlock_removes_entry(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    folder = tmp_path / "selected"
    folder.mkdir()
    (folder / "sample.txt").write_text("sample", encoding="utf-8")
    api = app.GrimVaultAPI()

    locked = api.lock_folder(
        str(folder), "LOW", ["What is the key?"], ["pumpkin"]
    )

    assert locked["ok"] is True
    assert len(locked["folders"]) == 1
    assert locked["folders"][0]["path"] == vault.normalize_path(folder)
    assert api.get_folders()["folders"] == locked["folders"]

    unlocked = api.unlock_folder(str(folder).upper(), ["pumpkin"])

    assert unlocked["success"] is True
    assert unlocked["folder"]["status"] == "TEMP_OPEN"
    assert api.get_folders()["folders"][0]["status"] == "TEMP_OPEN"


def test_existing_metadata_can_be_reregistered_without_reencrypting(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    folder = tmp_path / "outside-project"
    folder.mkdir()
    source = folder / "sample.txt"
    source.write_text("sample", encoding="utf-8")
    vault.lock_folder(folder, "LOW", ["answer"], ["Question?"])
    api = app.GrimVaultAPI()

    result = api.lock_folder(str(folder).swapcase(), "LOW", ["ignored"], ["ignored"])

    assert result["ok"] is True
    assert result["re_registered"] is True
    assert len(result["folders"]) == 1
    assert (folder / "sample.txt.crypt").is_file()
    assert json.loads(app.REGISTRY.read_text(encoding="utf-8")) == [
        vault.normalize_path(folder)
    ]


def test_orphaned_crypt_files_report_safe_recovery_error(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    folder = tmp_path / "orphan"
    folder.mkdir()
    orphan = folder / "secret.txt.crypt"
    orphan.write_bytes(b"ciphertext")

    result = app.GrimVaultAPI().lock_folder(
        str(folder), "LOW", ["answer"], ["Question?"]
    )

    assert result["ok"] is False
    assert "metadata" in result["error"]
    assert orphan.read_bytes() == b"ciphertext"


def test_registry_recovers_vault_metadata_under_project_root(tmp_path, monkeypatch):
    project = tmp_path / "project"
    folder = project / "sample_vault"
    folder.mkdir(parents=True)
    (folder / "sample.txt").write_text("sample", encoding="utf-8")
    vault.lock_folder(folder, "LOW", ["answer"], ["Question?"])
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    api = app.GrimVaultAPI()

    folders = api.get_folders()["folders"]

    assert len(folders) == 1
    assert folders[0]["path"] == vault.normalize_path(folder)
    assert json.loads(app.REGISTRY.read_text(encoding="utf-8")) == [
        vault.normalize_path(folder)
    ]


def test_sample_vault_lock_updates_sidebar_and_unlock_clears_it(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    sample_source = Path(__file__).resolve().parents[1] / "sample_vault"
    folder = project / "sample_vault"
    shutil.copytree(sample_source, folder)
    api = app.GrimVaultAPI()

    locked = api.lock_folder(
        str(folder), "LOW", ["What lights the path?"], ["lantern"]
    )

    assert locked["ok"] is True
    assert len(locked["folders"]) == 1
    assert locked["folders"][0]["importance"] == "LOW"
    assert (folder / "desktop.ini").is_file()
    assert "ghost.ico" in (folder / "desktop.ini").read_text(encoding="utf-16")

    unlocked = api.unlock_folder(str(folder), ["lantern"])

    assert unlocked["success"] is True
    assert unlocked["folder"]["status"] == "TEMP_OPEN"


def test_window_grows_maximizes_and_restores_by_stage():
    class FakeWindow:
        def __init__(self):
            self.on_top = False
            self.maximized = False
            self.calls = []

        def show(self):
            self.calls.append(("show",))

        def resize(self, width, height):
            self.calls.append(("resize", width, height))

        def maximize(self):
            self.calls.append(("maximize",))
            self.maximized = True

        def restore(self):
            self.calls.append(("restore",))
            self.maximized = False

    api = app.GrimVaultAPI()
    api.window = FakeWindow()
    api.normal_window_size = (1000, 700)
    api.expanded_window_size = (1200, 800)

    api._apply_guardian_window_state({"stage": 2})
    assert api.window.on_top is True
    assert ("resize", 1200, 800) in api.window.calls

    api._apply_guardian_window_state({"stage": 3})
    assert ("maximize",) in api.window.calls

    api._apply_guardian_window_state({"stage": 0})
    assert api.window.on_top is False
    assert ("restore",) in api.window.calls
    assert ("resize", 1000, 700) in api.window.calls

    already_maximized = app.GrimVaultAPI()
    already_maximized.window = FakeWindow()
    already_maximized.window.maximized = True
    already_maximized._apply_guardian_window_state({"stage": 2})
    assert not any(call[0] == "resize" for call in already_maximized.window.calls)


def test_wrong_vault_answers_return_live_escalation_payload(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    folder = tmp_path / "escalating-vault"
    folder.mkdir()
    (folder / "test.txt").write_text("test", encoding="utf-8")
    api = app.GrimVaultAPI()
    locked = api.lock_folder(
        str(folder), "LOW", ["What is the key?"], ["lantern"]
    )
    assert locked["ok"] is True

    states = [
        api.unlock_folder(str(folder), ["wrong"])["guardian"]
        for _ in range(3)
    ]

    assert [state["stage"] for state in states] == [1, 2, 3]
    assert [state["scale"] for state in states] == [1.25, 1.55, 1.9]
    assert api._window_stage == 3


def test_answers_are_verified_per_question_before_full_unlock(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    folder = tmp_path / "sequential-vault"
    folder.mkdir()
    source = folder / "letter.txt"
    source.write_text("hidden text", encoding="utf-8")
    api = app.GrimVaultAPI()
    locked = api.lock_folder(
        str(folder),
        "MEDIUM",
        ["What was your first toy?", "Name the moonlit garden."],
        ["wooden fox", "silver rose"],
    )
    assert locked["ok"] is True

    initial = api.get_vault(str(folder))
    assert initial["guardian"]["current_question"] == "What was your first toy?"
    first = api.submit_answer(str(folder), "wooden fox", 0)

    assert first["success"] is True
    assert first["complete"] is False
    assert first["guardian"]["expression"] == "smile"
    assert first["current_question"] == "Name the moonlit garden."
    assert source.with_name("letter.txt.crypt").is_file()
    assert not source.exists()

    next_question = api.ask_question(str(folder), 1)
    assert next_question["success"] is True
    assert next_question["guardian"]["current_question"] == "Name the moonlit garden."
    final = api.submit_answer(str(folder), "silver rose", 1)

    assert final["success"] is True
    assert final["complete"] is True
    assert source.with_name("letter.txt.crypt").is_file()
    assert not source.exists()

    unlocked = api.unlock_folder(str(folder), ["wooden fox", "silver rose"])

    assert unlocked["success"] is True
    assert source.read_text(encoding="utf-8") == "hidden text"
    assert unlocked["folder"]["status"] == "TEMP_OPEN"


def test_wrong_per_question_answer_returns_scare_without_decrypting(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    folder = tmp_path / "wrong-step-vault"
    folder.mkdir()
    source = folder / "letter.txt"
    source.write_text("hidden text", encoding="utf-8")
    api = app.GrimVaultAPI()
    assert api.lock_folder(
        str(folder), "LOW", ["What lights the path?"], ["lantern"]
    )["ok"]

    result = api.submit_answer(str(folder), "wrong", 0)

    assert result["success"] is False
    assert result["guardian"]["expression"] == "scare"
    assert result["guardian"]["scale"] == 1.25
    assert result["guardian"]["current_question"] == "What lights the path?"
    assert source.with_name("letter.txt.crypt").is_file()
    assert not source.exists()


def test_switching_vaults_resets_previous_guardian_and_window(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    api = app.GrimVaultAPI()
    folders = []
    for name in ("first", "second"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "test.txt").write_text(name, encoding="utf-8")
        result = api.lock_folder(str(folder), "LOW", ["Question?"], [name])
        assert result["ok"] is True
        folders.append(folder)

    api.get_vault(str(folders[0]))
    first_guardian = api.guardians[vault.normalize_path(folders[0])]
    first_guardian.on_wrong_answer()
    api._apply_guardian_window_state(first_guardian.state("wrong_answer"))
    assert api._window_stage == 1

    selected = api.get_vault(str(folders[1]))

    assert selected["guardian"]["stage"] == 0
    assert first_guardian.failed_attempts == 0
    assert api._window_stage == 0


def test_overlay_launch_is_frameless_opaque_and_requires_registered_vault(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    project.mkdir()
    folder = project / "sealed"
    folder.mkdir()
    (folder / "sample.txt").write_text("sample", encoding="utf-8")
    vault.lock_folder(folder, "LOW", ["lantern"], ["What lights the path?"])
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    monkeypatch.setattr(app, "_screen_dimensions", lambda: (1920, 1080))
    created = {}
    started = {}

    class FakeEvent:
        def __iadd__(self, callback):
            return self

    events = SimpleNamespace(loaded=FakeEvent(), closed=FakeEvent())
    window = SimpleNamespace(events=events)

    def create_window(title, url, **options):
        created.update(title=title, url=url, options=options)
        return window

    monkeypatch.setattr(app.webview, "create_window", create_window)
    monkeypatch.setattr(
        app.webview, "start", lambda **options: started.update(options)
    )

    app._start_overlay(str(folder))

    assert created["url"].endswith("overlay.html")
    assert created["options"]["frameless"] is True
    # transparent=False prevents the WebView2 composition deadlock (frozen cursor).
    assert created["options"]["transparent"] is False
    assert created["options"]["background_color"] == "#0b0d14"
    assert created["options"]["on_top"] is True
    assert created["options"]["width"] == 760
    assert created["options"]["height"] == 480
    assert created["options"]["x"] == 1136
    assert started == {"gui": "edgechromium", "debug": False}


def test_overlay_api_returns_normalized_target_question_and_reaction_payload(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(app, "PROJECT_DIR", project)
    monkeypatch.setattr(app, "REGISTRY", project / "vault_registry.json")
    folder = project / "sealed"
    folder.mkdir()
    (folder / "sample.txt").write_text("sample", encoding="utf-8")
    vault.lock_folder(
        folder, "LOW", ["lantern"], ["What lights the path?"]
    )
    api = app.GrimVaultAPI(
        overlay_mode=True,
        overlay_target=str(folder / ".." / "sealed"),
    )
    api.get_folders()

    result = api.get_overlay_state()

    assert api.overlay_target == vault.normalize_path(folder)
    assert result["folder"]["path"] == vault.normalize_path(folder)
    assert result["level"] == "LOW"
    assert result["current_question"] == "What lights the path?"
    assert result["step"] == 1
    assert result["total_steps"] == 1
    assert result["dialogue"]
    assert result["expression"] == "idle"
    assert result["scale"] == 1.0


def test_async_api_returns_before_background_operation_finishes(monkeypatch):
    api = app.GrimVaultAPI()
    api.enable_async_api()

    def slow_operation(*_args):
        time.sleep(0.15)
        return {"success": True}

    monkeypatch.setattr(api, "_submit_answer_sync", slow_operation)
    started = time.perf_counter()
    response = api.submit_answer("unused", "answer")
    elapsed = time.perf_counter() - started

    assert response["pending"] is True
    assert elapsed < 0.1
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        result = api.poll_api_task(response["task_id"])
        if result["done"]:
            break
        time.sleep(0.01)
    assert result == {"done": True, "result": {"success": True}}


def test_folder_picker_runs_directly_and_returns_cancelled_result(monkeypatch):
    import threading

    calling_thread = threading.get_ident()
    dialog_threads = []

    class FakeWindow:
        def create_file_dialog(self, *_args, **_kwargs):
            dialog_threads.append(threading.get_ident())
            return None

    api = app.GrimVaultAPI()
    api.enable_async_api()
    api.window = FakeWindow()

    assert api.select_folder() == {"selected": False}
    assert dialog_threads == [calling_thread]


def test_dashboard_uses_edgechromium_and_opaque_framed_window(monkeypatch):
    class FakeEvent:
        def __iadd__(self, callback):
            return self

    events = SimpleNamespace(
        maximized=FakeEvent(),
        restored=FakeEvent(),
    )
    window = SimpleNamespace(events=events)
    created = {}
    started = {}
    monkeypatch.setattr(sys, "argv", ["app.py"])
    monkeypatch.setattr(app, "_window_sizes", lambda: ((1000, 700), (1200, 800)))
    monkeypatch.setattr(app.GrimVaultAPI, "get_folders", lambda _api: {"folders": []})
    monkeypatch.setattr(
        app.webview,
        "create_window",
        lambda _title, _url, **options: created.update(options=options) or window,
    )
    monkeypatch.setattr(app.webview, "start", lambda **options: started.update(options))

    app.main()

    assert created["options"]["transparent"] is False
    assert created["options"]["frameless"] is False
    assert started == {"gui": "edgechromium", "debug": False}
