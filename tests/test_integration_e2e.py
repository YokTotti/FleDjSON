"""アプリ全体を起動し、画面からの操作と同じ入口を通して動かすテスト。"""
import json
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import flet as ft
import pytest

from app import FleDjSONApp
from feedback import OperationStatus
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
    app.managers["settings_manager"]._event_hub.stop()


@pytest.fixture
def json_file(tmp_path):
    path = tmp_path / "work" / "records.json"
    path.parent.mkdir()
    path.write_text(json.dumps(RECORDS), encoding="utf-8")
    return path


@pytest.fixture
def other_file(json_file):
    path = json_file.with_name("other.json")
    path.write_text('[{"id": "x", "name": "Other"}]', encoding="utf-8")
    return path


def open_file(app, path):
    app.on_file_selected(SimpleNamespace(files=[SimpleNamespace(path=str(path))]))


def press_save(app):
    app.on_keyboard(SimpleNamespace(key="S", ctrl=True, meta=False, shift=False, alt=False))


def edit(app, node_id, **values):
    app.app_state["selected_node_id"] = node_id
    app.app_state["edit_buffer"] = values
    app.app_state["is_dirty"] = True


@contextmanager
def paused(monkeypatch, name, action, *args):
    """actionを別スレッドで動かし、json.loadまたはjson.dumpsの途中で止める。with文を抜けると最後まで進める"""
    original, started, resume = getattr(json, name), threading.Event(), threading.Event()

    def wait_first(*args, **kwargs):
        if not started.is_set():
            started.set()
            assert resume.wait(10)
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(json, name, wait_first)
        thread = threading.Thread(target=action, args=args)
        thread.start()
        assert started.wait(10)
        try:
            yield
        finally:
            resume.set()
            thread.join(10)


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


def test_no_message_is_shown_in_a_way_flet_ignores():
    # Flet 0.28では、これらに代入しても画面に何も出ない
    ignored = re.compile(r"\bpage\.(snack_bar|dialog|banner|bottom_sheet)\s*=(?!=)")
    source = Path(__file__).parent.parent / "src"
    assert [path.name for path in source.rglob("*.py") if ignored.search(path.read_text(encoding="utf-8"))] == []


def operations(app):
    """「処理中」の表示を出した操作の結果"""
    return [operation["status"] for operation in app.managers["feedback_manager"].operations.values()]


def test_startup(app):
    assert len(app.page.controls) == 2
    # 通知は、読み込み中の表示などに隠れないように一番手前に出す
    assert app.page.overlay[-1].data == NOTIFICATION_AREA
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


@pytest.mark.parametrize("save, results", [
    pytest.param(lambda app, path: press_save(app), [], id="shortcut"),
    pytest.param(
        lambda app, path: app.on_save_file_result(SimpleNamespace(path=str(path))), [OperationStatus.ERROR], id="save_as"
    ),
])
def test_failed_save_is_reported(app, json_file, save, results):
    open_file(app, json_file)
    app.app_state["raw_data"].append({"id": "x", "value": object()})
    save(app, json_file)

    message, = notifications(app)
    assert message.startswith("[ERROR] ファイルの保存に失敗しました: ")
    assert operations(app) == [OperationStatus.SUCCESS, *results]
    assert toast(app) is None
    assert read(json_file) == RECORDS


def test_missing_file_is_reported_once(app, tmp_path):
    with pytest.raises(Exception, match="missing.json"):
        open_file(app, tmp_path / "missing.json")
    assert app.app_state["raw_data"] is None
    assert app.managers["error_handler"].get_error_stats()["total_errors"] == 1
    assert toast(app) == "ファイル 'missing.json' が見つかりません。"
    assert notifications(app) == []


def test_broken_file_is_reported_and_open_file_stays(app, json_file):
    broken = json_file.with_name("broken.json")
    broken.write_text('[{"id": "a"},\n {"id": }]', encoding="utf-8")
    open_file(app, json_file)
    app.managers["ui_state_manager"].select_node("a")
    summary = app.ui_controls["analysis_result_summary_text"].value
    open_file(app, broken)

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


def test_broken_file_opened_first(app, json_file):
    json_file.write_text("[", encoding="utf-8")
    open_file(app, json_file)
    assert operations(app) == [OperationStatus.ERROR]
    assert app.ui_controls["save_button"].disabled is True
    assert app.main_content_area.current.visible is False
    assert app.app_state["recently_opened_files"] == []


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


def delete_field(app, path):
    """追加フォームの項目の×を押し、確認に「はい」と答える"""
    app.managers["form_manager"].confirm_delete_field(SimpleNamespace(page=app.page), path, path.split(".")[-1])
    app.page.open.call_args.args[0].actions[0].on_click(None)


def test_delete_every_field(app, json_file):
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    for path in ("id", "name", "children"):
        delete_field(app, path)
    assert app.app_state["edit_buffer"] == {}

    app.managers["form_manager"].commit_new_node(SimpleNamespace(page=app.page))
    assert len(app.app_state["raw_data"]) == 2

    # 追加し直すときは、項目がそろった状態から始める
    app.managers["ui_state_manager"].set_add_mode(False)
    app.on_add_data_button_click(None)
    assert set(app.app_state["edit_buffer"]) == {"id", "name", "children"}


def test_delete_only_list_item(app, json_file):
    json_file.write_text('[{"tags": ["x"]}]', encoding="utf-8")
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    assert app.app_state["edit_buffer"] == {"tags[0]": ""}
    app.managers["form_manager"].delete_list_item_in_add_mode(SimpleNamespace(page=app.page), "tags", 0)
    assert "tags[0]" not in app.app_state["edit_buffer"]


def test_delete_list_item_whose_fields_are_all_deleted(app, json_file):
    json_file.write_text('[{"id": "a", "items": [{"k": "v", "n": 1}]}]', encoding="utf-8")
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    delete_field(app, "items[0].k")
    delete_field(app, "items[0].n")
    assert app.app_state["edit_buffer"]["items[0]"] == {}

    app.app_state["edit_buffer"]["items[1].k"] = "残る"
    app.managers["form_manager"].delete_list_item_in_add_mode(SimpleNamespace(page=app.page), "items", 0)
    assert notifications(app) == ["[INFO] 項目 0 を削除しました"]
    assert app.app_state["edit_buffer"] == {"id": "new_item_1", "items[0].k": "残る"}


def test_delete_confirmation_after_leaving_add_mode(app, json_file, other_file):
    open_file(app, json_file)
    app.on_add_data_button_click(None)
    app.managers["form_manager"].confirm_delete_field(SimpleNamespace(page=app.page), "name", "name")
    open_file(app, other_file)
    form = app.ui_controls["detail_form_column"].controls
    app.page.open.call_args.args[0].actions[0].on_click(None)
    assert app.ui_controls["detail_form_column"].controls is form


def test_move_mode_explains_why_editing_is_blocked(app, json_file):
    open_file(app, json_file)
    app.app_state["tree_drag_locked"] = False
    app.managers["ui_state_manager"].select_node("a")
    message, = notifications(app)
    assert message.startswith("[WARNING] 移動モード中は編集できません。")


SKIPPED = "[WARNING] 別のファイルを開く操作をしたため、保存しませんでした"


def test_save_shortcut_while_opening_another_file(app, json_file, other_file, monkeypatch):
    open_file(app, json_file)
    edit(app, "a", name="Alicia")
    before = other_file.read_bytes()
    with paused(monkeypatch, "load", open_file, app, other_file):
        press_save(app)
        assert notifications(app) == [SKIPPED]

    assert read(json_file) == RECORDS
    assert other_file.read_bytes() == before
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)


def test_save_as_while_opening_another_file(app, json_file, other_file, monkeypatch):
    copy = json_file.with_name("copy.json")
    open_file(app, json_file)
    with paused(monkeypatch, "load", open_file, app, other_file):
        app.on_save_file_result(SimpleNamespace(path=str(copy)))
        assert notifications(app) == [SKIPPED]

    assert not copy.exists()
    assert app.app_state["current_file"] == str(other_file)


def test_save_as_suggests_the_file_being_opened(app, json_file, other_file, monkeypatch):
    app.save_file_picker.save_file = MagicMock()
    open_file(app, json_file)
    with paused(monkeypatch, "load", open_file, app, other_file):
        button = threading.Thread(target=app.trigger_save_as_dialog)
        button.start()
        button.join(0.2)
    button.join(10)
    assert app.save_file_picker.save_file.call_args.kwargs["file_name"] == "other.json"


def test_save_confirmation_is_only_for_the_file_it_was_opened_for(app, json_file, other_file):
    open_file(app, json_file)
    app.app_state["node_deleted_since_last_save"] = True
    press_save(app)
    dialog = app.page.overlay[-1].content.controls[1].content
    open_file(app, other_file)
    dialog.content.controls[-1].controls[1].on_click(None)

    assert notifications(app) == [SKIPPED]
    assert read(json_file) == RECORDS


def test_open_another_file_while_saving(app, json_file, other_file, monkeypatch):
    open_file(app, json_file)
    edit(app, "a", name="Alicia")
    opening = threading.Thread(target=open_file, args=(app, other_file))
    with paused(monkeypatch, "dumps", press_save, app):
        opening.start()
        opening.join(0.2)
    opening.join(10)

    assert read(json_file) == [{**RECORDS[0], "name": "Alicia"}, RECORDS[1]]
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)
    assert app.page.title == "FleDjSON - other.json"


def test_last_opened_file_stays_open(app, json_file, other_file, monkeypatch):
    second = threading.Thread(target=open_file, args=(app, other_file))
    with paused(monkeypatch, "load", open_file, app, json_file):
        second.start()
        second.join(0.2)
    second.join(10)
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)
    assert app.ui_controls["loading_indicator"].visible is False
