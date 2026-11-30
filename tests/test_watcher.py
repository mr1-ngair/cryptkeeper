from pathlib import Path
from types import SimpleNamespace

import watcher
from watcher import (
    find_open_vault,
    newly_opened_vaults,
    should_relock_temporary_vault,
)


def test_finds_explorer_path_inside_locked_vault(tmp_path: Path):
    root = tmp_path / "sealed"
    nested = root / "subfolder"

    assert find_open_vault([nested], [root]) == root


def test_active_explorer_title_fallback_matches_vault_name(tmp_path: Path):
    root = tmp_path / "sealed"

    assert find_open_vault([], [root], "sealed - File Explorer") == root


def test_unrelated_explorer_path_does_not_match(tmp_path: Path):
    root = tmp_path / "sealed"
    unrelated = tmp_path / "sealed-not-this-one"

    assert find_open_vault([unrelated], [root]) is None


def test_gate_trigger_is_debounced_while_folder_remains_open(tmp_path: Path):
    root = tmp_path / "sealed"
    key = str(root)
    matches = {key: root}

    assert newly_opened_vaults(matches, set(), {}, 100) == [(key, root)]
    assert newly_opened_vaults(matches, {key}, {key: 100}, 200) == []
    assert newly_opened_vaults(matches, set(), {key: 100}, 120) == []
    assert newly_opened_vaults(matches, set(), {key: 100}, 161) == [(key, root)]


def test_watcher_launches_floating_overlay_for_registered_vault(
    tmp_path: Path, monkeypatch, capsys
):
    root = tmp_path / "sealed"
    commands = []
    class Process:
        def poll(self):
            return None

    monkeypatch.setattr(watcher, "APP_PATH", tmp_path / "app.py")
    monkeypatch.setattr(watcher, "ACTIVE_OVERLAY_PIDS", {})
    monkeypatch.setattr(
        watcher.subprocess,
        "Popen",
        lambda command, **_kwargs: (commands.append(command) or Process()),
    )

    watcher._launch_gate(root)
    watcher._launch_gate(root)

    assert commands == [[
        watcher.sys.executable,
        str(tmp_path / "app.py"),
        "--overlay",
        "--target",
        watcher.vault.normalize_path(root),
    ]]
    assert "[WATCHER] Locked folder accessed:" in capsys.readouterr().out


def test_explorer_observations_include_selected_folder_only_when_foreground(
    tmp_path: Path, monkeypatch
):
    root = tmp_path / "folder with space"
    root.mkdir()
    location = tmp_path.as_uri()
    explorer = SimpleNamespace(
        LocationURL=location,
        HWND=42,
        Document=SimpleNamespace(
            SelectedItems=lambda: [SimpleNamespace(Path=str(root))]
        ),
    )
    monkeypatch.setattr(watcher, "Dispatch", lambda _name: SimpleNamespace(
        Windows=lambda: [explorer]
    ))

    navigation, selected = watcher._explorer_observations(42)
    _, background_selection = watcher._explorer_observations(24)

    assert navigation == [Path(watcher.vault.normalize_path(tmp_path))]
    assert selected == [Path(watcher.vault.normalize_path(root))]
    assert background_selection == []


def test_temporary_vault_relocks_only_after_it_was_opened_and_grace_elapsed(
    tmp_path: Path,
):
    root = tmp_path / "temporary"
    seen = set()
    key = watcher.vault.normalize_path(root)

    assert not should_relock_temporary_vault([], root, seen, 10, 14)
    assert should_relock_temporary_vault([root], root, seen, 10, 14) is False
    assert key in seen
    assert not should_relock_temporary_vault([], root, seen, 10, 14.9)
    assert should_relock_temporary_vault([], root, seen, 10, 15)
