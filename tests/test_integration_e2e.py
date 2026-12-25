"""アプリ全体を起動し、画面からの操作と同じ入口を通して動かすテスト。"""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import FleDjSONApp

RECORDS = [
    {"id": "a", "name": "Alice", "children": ["b"]},
    {"id": "b", "name": "Bob", "children": []},
]


@pytest.fixture
def app():
    page = MagicMock(overlay=[], controls=[])
    page.add = lambda *controls: page.controls.extend(controls)
    app = FleDjSONApp(page)
    app.run()
    yield app
    app.managers["settings_manager"]._event_hub.stop()


@pytest.fixture
def json_file(tmp_path):
    path = tmp_path / "work" / "records.json"
    path.parent.mkdir()
    path.write_text(json.dumps(RECORDS), encoding="utf-8")
    return path


def open_file(app, path):
    app.on_file_selected(SimpleNamespace(files=[SimpleNamespace(path=str(path))]))


def press_save(app):
    app.on_keyboard(SimpleNamespace(key="S", ctrl=True, meta=False, shift=False, alt=False))


def edit(app, node_id, **values):
    app.app_state["selected_node_id"] = node_id
    app.app_state["edit_buffer"] = values
    app.app_state["is_dirty"] = True


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_startup(app):
    assert len(app.page.controls) == 2
    for name in ("data", "ui", "form", "search", "drag_drop", "analysis", "ui_state"):
        assert app.app_state[f"{name}_manager"] is app.managers[f"{name}_manager"]


def test_open_file(app, json_file):
    open_file(app, json_file)

    assert app.app_state["raw_data"] == RECORDS
    assert app.app_state["root_ids"] == ["a"]
    assert app.ui_controls["selected_file_path_text"].value == "records.json"
    assert app.ui_controls["save_button"].disabled is False
    assert app.main_content_area.current.visible is True


def test_recent_files_are_unique_and_limited(app):
    for name in ["1", "2", "3", "4", "5", "6", "3"]:
        app.update_recent_files(name)
    assert app.app_state["recently_opened_files"] == ["3", "6", "5", "4", "2"]


def test_shortcut_saves_pending_edit(app, json_file):
    open_file(app, json_file)
    edit(app, "b", name="Bobby")
    press_save(app)

    assert read(json_file) == [RECORDS[0], {**RECORDS[1], "name": "Bobby"}]
    assert app.app_state["is_dirty"] is False


def test_shortcut_after_delete_asks_first(app, json_file):
    open_file(app, json_file)
    app.managers["data_manager"].delete_node("b")
    press_save(app)
    assert read(json_file) == RECORDS

    app.save_file_directly(str(json_file))
    assert read(json_file) == [{"id": "a", "name": "Alice", "children": []}]


def test_save_as_keeps_backup_of_overwritten_file(app, json_file):
    other = json_file.with_name("other.json")
    other.write_text('"old"', encoding="utf-8")
    open_file(app, json_file)
    app.on_save_file_result(SimpleNamespace(path=str(other)))

    assert read(other) == RECORDS
    assert app.app_state["current_file"] == str(other)
    backups = list((json_file.parent.parent / "backup").iterdir())
    assert [read(backup) for backup in backups] == ["old"]


def test_failed_save_is_reported(app, json_file, monkeypatch):
    show_error = MagicMock()
    monkeypatch.setattr(app.managers["feedback_manager"], "show_error", show_error)
    open_file(app, json_file)
    app.app_state["raw_data"].append({"id": "x", "value": object()})
    press_save(app)

    show_error.assert_called_once()
    assert read(json_file) == RECORDS


def test_missing_file_is_reported(app, tmp_path):
    with pytest.raises(Exception, match="missing.json"):
        open_file(app, tmp_path / "missing.json")
    assert app.app_state["raw_data"] is None
    assert app.managers["error_handler"].get_error_stats()["error_counts_by_category"]["FILE_IO"] > 0
