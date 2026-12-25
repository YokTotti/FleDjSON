"""アプリ全体を起動し、画面からの操作と同じ入口を通して動かすテスト。"""
import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import flet as ft
import pytest

from app import FleDjSONApp
from notification_system import NOTIFICATION_AREA

RECORDS = [
    {"id": "a", "name": "Alice", "children": ["b"]},
    {"id": "b", "name": "Bob", "children": []},
]


@pytest.fixture
def app():
    page = MagicMock(spec=ft.Page, overlay=[], controls=[])
    page.add = lambda *controls: page.controls.extend(controls)
    app = FleDjSONApp(page)
    app.run()
    yield app
    # Flet 0.28では、これらに代入しても画面に何も出ない
    assert not {"snack_bar", "dialog", "banner", "bottom_sheet"} & set(vars(page))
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


def notifications(app):
    """画面に出ている通知の文"""
    areas = [control for control in app.page.overlay if control.data == NOTIFICATION_AREA]
    return [notification.content.controls[0].value for area in areas for notification in area.controls]


def toast(app):
    """操作の結果を知らせるトーストの文。表示されていなければNone"""
    container = app.ui_controls["toast_container"]
    return container.content.controls[1].value if container.visible else None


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
    assert notifications(app) == ["[OK] ファイルを保存しました: other.json"]


@pytest.mark.parametrize("save", [
    pytest.param(lambda app, path: press_save(app), id="shortcut"),
    pytest.param(lambda app, path: app.on_save_file_result(SimpleNamespace(path=str(path))), id="save_as"),
])
def test_failed_save_is_reported(app, json_file, save):
    open_file(app, json_file)
    app.app_state["raw_data"].append({"id": "x", "value": object()})
    save(app, json_file)

    message, = notifications(app)
    assert message.startswith("[ERROR] ファイルの保存に失敗しました: ")
    assert toast(app) is None
    assert read(json_file) == RECORDS


def test_missing_file_is_reported_once(app, tmp_path):
    with pytest.raises(Exception, match="missing.json"):
        open_file(app, tmp_path / "missing.json")
    assert app.app_state["raw_data"] is None
    assert app.managers["error_handler"].get_error_stats()["total_errors"] == 1
    assert toast(app) == "ファイル 'missing.json' が見つかりません。"
    assert notifications(app) == []


@pytest.mark.parametrize("padding", [
    pytest.param("", id="small"),
    pytest.param(" " * 11 * 1024 * 1024, id="large"),  # 10MBを超えると裏で読み込む
])
def test_broken_file_is_reported_and_open_file_stays(app, json_file, padding):
    broken = json_file.with_name("broken.json")
    broken.write_text('[{"id": "a"},\n {"id": }]' + padding, encoding="utf-8")
    open_file(app, json_file)
    app.managers["ui_state_manager"].select_node("a")
    summary = app.ui_controls["analysis_result_summary_text"].value
    open_file(app, broken)

    deadline = time.monotonic() + 10
    while not notifications(app) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert notifications(app) == ["[ERROR] JSONの解析に失敗しました: Expecting value (行 2, 列 9)"]
    assert app.app_state["raw_data"] == RECORDS
    assert app.ui_controls["selected_file_path_text"].value == "records.json"
    assert app.ui_controls["analysis_result_summary_text"].value == summary
    assert app.app_state["selected_node_id"] == "a"

    # 開いていたデータで、壊れたファイルを上書きしない
    before = broken.read_bytes()
    press_save(app)
    assert app.app_state["current_file"] == str(json_file)
    assert broken.read_bytes() == before


def test_shortcut_without_file(app):
    press_save(app)
    assert toast(app) == "保存するファイルがありません"


@pytest.mark.parametrize("enabled, message", [
    (True, "自動連番機能を有効にしました"), (False, "自動連番機能を無効にしました"),
])
def test_auto_renumber_switch(app, enabled, message):
    app.on_auto_renumber_change(SimpleNamespace(control=SimpleNamespace(value=enabled)))
    assert app.app_state["auto_renumber_enabled"] is enabled
    assert toast(app) == message


def test_rejected_id_stays_visible_after_saving(app, json_file):
    open_file(app, json_file)
    edit(app, "b", id="a", name="Bobby")
    press_save(app)

    assert read(json_file) == [RECORDS[0], {**RECORDS[1], "name": "Bobby"}]
    assert notifications(app) == ["[ERROR] エラー: ID 'a' は既に使用されています", "[OK] 上書き保存しました"]


def test_add_node(app, json_file):
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    form = app.managers["form_manager"]
    event = SimpleNamespace(page=app.page)

    app.app_state["edit_buffer"]["id"] = "a"
    form.commit_new_node(event)
    assert notifications(app) == ["[ERROR] ID 'a' は既に使用されています。別のIDを指定してください。"]

    app.app_state["edit_buffer"]["id"] = "c"
    form.commit_new_node(event)
    assert notifications(app)[1:] == ["[OK] 新しいノードを追加しました (ID: c)"]
    assert app.app_state["raw_data"][2]["id"] == "c"


@pytest.mark.parametrize("answer, remains", [("はい", False), ("いいえ", True)])
def test_delete_field_asks_first(app, json_file, answer, remains):
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    assert "name" in app.app_state["edit_buffer"]
    app.managers["form_manager"].confirm_delete_field(SimpleNamespace(page=app.page), "name", "name")

    dialog = app.page.open.call_args.args[0]
    assert dialog.content.value == "'name'フィールドを削除しますか？"
    next(button for button in dialog.actions if button.text == answer).on_click(None)
    app.page.close.assert_called_once_with(dialog)
    assert ("name" in app.app_state["edit_buffer"]) is remains


def test_move_mode_explains_why_editing_is_blocked(app, json_file):
    open_file(app, json_file)
    app.app_state["tree_drag_locked"] = False
    app.managers["ui_state_manager"].select_node("a")
    message, = notifications(app)
    assert message.startswith("[WARNING] 移動モード中は編集できません。")
