"""アプリ全体を起動し、画面からの操作と同じ入口を通して動かすテスト。"""
import json
import os
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import flet as ft
import pytest

from app import FleDjSONApp
from feedback import OperationStatus
from notification_system import NOTIFICATION_AREA
from tests.test_save_roundtrip import walk

RECORDS = [
    {"id": "a", "name": "Alice", "children": ["b"]},
    {"id": "b", "name": "Bob", "children": []},
]


@pytest.fixture
def app(client):
    app = FleDjSONApp(client.page)
    app.client = client
    app.run()
    client.settle()
    app.unhandled = []
    report = client.session.error
    client.session.error = lambda message: (app.unhandled.append(message), report(message))
    yield app
    app.managers["settings_manager"]._event_hub.stop()
    assert app.unhandled == [], "処理されない例外が発生した"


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


def buttons(controls, label):
    """文字かアイコンがlabelのボタン"""
    kinds = (ft.Button, ft.OutlinedButton, ft.TextButton, ft.IconButton)
    return [c for c in walk(controls) if isinstance(c, kinds) and label in (getattr(c, "content", None), c.icon)]


def open_button(app, path):
    """「JSONファイルを選択」を押したらpathが選ばれるようにして、そのボタンを返す"""
    app.client.answers["pick_files"] = [{"id": 0, "name": Path(path).name, "size": 1, "path": str(path)}]
    button, = buttons(app.page.controls, ft.Icons.UPLOAD_FILE)
    return button


def open_file(app, path):
    app.client.fire(open_button(app, path), "click")


def save_as(app, path):
    app.client.answers["save_file"] = str(path)
    app.client.fire(app.ui_controls["save_button"], "click")


KEY_S = {"key": "S", "ctrl": True, "meta": False, "shift": False, "alt": False}


def press_save(app):
    app.client.fire(app.page, "keyboard_event", KEY_S)


def press_add(app):
    """「データ追加」を押して、追加フォームを開くか閉じる"""
    app.client.fire(app.ui_controls["add_data_button"], "click")


def answer(app, label):
    """開いているダイアログのボタンを押す"""
    dialog, = app.client.dialogs()
    app.client.fire(next(button for button in dialog.actions if button.content == label), "click")
    assert not dialog.open


def edit(app, node_id, **values):
    app.app_state["selected_node_id"] = node_id
    app.app_state["edit_buffer"] = values
    app.app_state["is_dirty"] = True


@contextmanager
def paused(app, monkeypatch, path):
    """pathのファイルを開き、読み込んでいる途中で止める。with文を抜けると最後まで進める"""
    load, started, resume = json.load, threading.Event(), threading.Event()

    def wait(file):
        started.set()
        assert resume.wait(10)
        return load(file)

    with monkeypatch.context() as patch:
        patch.setattr(json, "load", wait)
        opening = app.client.start(open_button(app, path), "click")
        assert started.wait(10)
        try:
            yield
        finally:
            resume.set()
            app.client.run(opening)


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
    # これらに代入しても、画面には何も出ない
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
    save_as(app, other)

    assert read(other) == RECORDS
    assert app.app_state["current_file"] == str(other)
    backups = list((json_file.parent.parent / "backup").iterdir())
    assert [read(backup) for backup in backups] == ["old"]
    assert notifications(app) == ["[OK] ファイルを保存しました: other.json"]


@pytest.mark.parametrize("save, results", [
    pytest.param(lambda app, path: press_save(app), [], id="shortcut"),
    pytest.param(
        lambda app, path: save_as(app, path), [OperationStatus.ERROR], id="save_as"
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


def set_checkbox(app, checkbox, value):
    app.client.session.apply_patch(checkbox._i, {"value": value})
    app.client.fire(checkbox, "change", value)


@pytest.mark.parametrize("enabled, message", [
    (True, "自動連番機能を有効にしました"), (False, "自動連番機能を無効にしました"),
])
def test_auto_renumber_switch(app, enabled, message):
    set_checkbox(app, app.auto_renumber_checkbox, enabled)
    assert app.app_state["auto_renumber_enabled"] is enabled
    assert toast(app) == message


@pytest.mark.parametrize("path, text, message", [
    ("id", "a", "ID 'a' は既に使用されています"),
    ("id", " ", "ID"),
    ("matrix[0]", "[1", "JSON"),
])
@pytest.mark.parametrize("save", ["ctrl_s", "button", "save_as"])
def test_nothing_is_saved_while_input_is_invalid(app, json_file, tmp_path, path, text, message, save):
    records = [{"id": "a", "name": "Alice", "matrix": [[1]]}, {"id": "b", "name": "Bob", "matrix": [[2]]}]
    json_file.write_text(json.dumps(records), encoding="utf-8")
    copied = tmp_path / "copy.json"
    save_edit = {
        "ctrl_s": lambda: press_save(app),
        "button": lambda: click(app, "変更を反映"),
        "save_as": lambda: save_as(app, copied),
    }[save]
    open_file(app, json_file)
    select(app, "b")
    type_text(app, "name", "Bobby")
    type_text(app, path, text)
    for _ in range(2):
        save_edit()
        assert read(json_file) == app.app_state["raw_data"] == records
        assert not copied.exists()
        assert [n for n in notifications(app) if not n.startswith("[ERROR]")] == []
        assert message in notifications(app)[-1]
        assert (fields(app)["name"].value, fields(app)[path].value) == ("Bobby", text)
        assert save_buttons(app) == [True, True]

    type_text(app, path, {"id": "c", "matrix[0]": "[3]"}[path])
    save_edit()
    expected = {**records[1], "name": "Bobby", **{"id": {"id": "c"}, "matrix[0]": {"matrix": [[3]]}}[path]}
    assert app.app_state["raw_data"] == [records[0], expected]
    if save != "button":
        assert read(copied if save == "save_as" else json_file) == [records[0], expected]


def test_save_while_adding_node(app, json_file):
    open_file(app, json_file)
    press_add(app)
    press_save(app)
    assert notifications(app) == ["[OK] 上書き保存しました"]
    type_text(app, "name", "Carol")
    press_save(app)
    assert notifications(app)[-1] == "[ERROR] 追加中のノードがあります。追加するか取り消してから保存してください"
    assert fields(app)["name"].value == "Carol"
    assert read(json_file) == RECORDS


def test_input_during_save_stays_unsaved(app, json_file, monkeypatch):
    """ファイルに書いている間に入力した内容を、保存済みとして扱わない"""
    open_file(app, json_file)
    select(app, "b")
    type_text(app, "name", "Bobby")
    save = app.managers["data_manager"].save_json_file
    monkeypatch.setattr(app.managers["data_manager"], "save_json_file", lambda path: save(path) and not type_text(app, "name", "Robert"))
    press_save(app)
    assert read(json_file)[1]["name"] == "Bobby"
    assert app.app_state["is_dirty"] and save_buttons(app) == [True, True]
    press_save(app)
    assert read(json_file)[1]["name"] == "Robert"


@pytest.mark.parametrize("failure", ["encoding", "disk_full", "read_only"])
def test_failed_write_keeps_file(app, json_file, monkeypatch, failure):
    open_file(app, json_file)
    before = json_file.read_bytes()
    if failure == "encoding":
        app.app_state["raw_data"][0]["name"] = "\ud800"
    elif failure == "disk_full":
        monkeypatch.setattr("os.fsync", MagicMock(side_effect=OSError(28, "No space left on device")))
    else:
        json_file.chmod(0o444)
    app.app_state["raw_data"][1]["name"] = "Bobby"
    press_save(app)
    assert json_file.read_bytes() == before
    assert [path.name for path in json_file.parent.iterdir() if path.suffix == ".tmp"] == []
    assert len(notifications(app)) == 1 and notifications(app)[0].startswith("[ERROR]")


def test_private_file_is_not_readable_while_saving(app, json_file, monkeypatch):
    json_file.chmod(0o600)
    open_file(app, json_file)
    modes, sync = [], os.fsync
    monkeypatch.setattr("os.fsync", lambda fd: modes.append(os.fstat(fd).st_mode & 0o777) or sync(fd))
    press_save(app)
    assert modes == [0o600]
    assert json_file.stat().st_mode & 0o777 == 0o600


def test_save_keeps_link_and_permissions(app, json_file, tmp_path):
    json_file.chmod(0o640)
    link = tmp_path / "link.json"
    link.symlink_to(json_file)
    open_file(app, link)
    select(app, "b")
    type_text(app, "name", "Bobby")
    press_save(app)
    assert link.is_symlink()
    assert read(json_file)[1]["name"] == "Bobby"
    assert json_file.stat().st_mode & 0o777 == 0o640


def test_add_node(app, json_file):
    open_file(app, json_file)
    press_add(app)
    type_text(app, "id", "a")
    click(app, "ノードを追加")
    assert notifications(app) == ["[ERROR] ID 'a' は既に使用されています。別のIDを指定してください。"]

    type_text(app, "id", "c")
    click(app, "ノードを追加")
    assert notifications(app)[1:] == ["[OK] 新しいノードを追加しました (ID: c)"]
    assert app.app_state["raw_data"][2]["id"] == "c"


@pytest.mark.parametrize("label, remains", [("はい", False), ("いいえ", True)])
def test_delete_field_asks_first(app, json_file, label, remains):
    open_file(app, json_file)
    press_add(app)
    assert "name" in app.app_state["edit_buffer"]
    press_icon(app, ft.Icons.CLOSE, "name")
    assert app.client.dialogs()[0].content.value == "'name'フィールドを削除しますか？"
    answer(app, label)
    assert ("name" in app.app_state["edit_buffer"]) is remains


def press_icon(app, icon, path, index=None):
    """フォームの項目に付いているアイコンのボタンを押す"""
    button, = [
        button for button in buttons(app.ui_controls["detail_form_column"].controls, icon)
        if button.data["key_path"] == path and button.data.get("index") == index
    ]
    app.client.fire(button, "click")


def delete_item(app, path, index):
    press_icon(app, ft.Icons.DELETE_OUTLINE, path, index)


def add_item(app, path):
    """pathのリストの「項目を追加」を押す"""
    controls = buttons(app.ui_controls["detail_form_column"].controls, ft.Icons.ADD)
    button, = [button for button in controls if getattr(button.on_click, "__defaults__", None) == (path,)]
    app.client.fire(button, "click")


def delete_field(app, path):
    """追加フォームの項目の×を押し、確認に「はい」と答える"""
    press_icon(app, ft.Icons.CLOSE, path)
    answer(app, "はい")


def test_delete_every_field(app, json_file):
    json_file.write_text('[{"id": "a", "name": "Alice"}, {"id": "b", "name": "Bob"}]', encoding="utf-8")
    open_file(app, json_file)
    press_add(app)
    for path in ("id", "name"):
        delete_field(app, path)
    assert app.app_state["edit_buffer"] == {}

    click(app, "ノードを追加")
    assert len(app.app_state["raw_data"]) == 2

    # 追加し直すときは、項目がそろった状態から始める
    press_add(app)
    press_add(app)
    assert set(app.app_state["edit_buffer"]) == {"id", "name"}


def test_delete_only_list_item(app, json_file):
    json_file.write_text('[{"tags": ["x"]}]', encoding="utf-8")
    open_file(app, json_file)
    press_add(app)
    assert app.app_state["edit_buffer"] == {"tags[0]": ""}
    delete_item(app, "tags", 0)
    assert "tags[0]" not in app.app_state["edit_buffer"]


def test_delete_list_item_whose_fields_are_all_deleted(app, json_file):
    json_file.write_text('[{"id": "a", "items": [{"k": "v", "n": 1}]}]', encoding="utf-8")
    open_file(app, json_file)
    press_add(app)
    delete_field(app, "items[0].k")
    delete_field(app, "items[0].n")
    assert app.app_state["edit_buffer"]["items[0]"] == {}

    app.app_state["edit_buffer"]["items[1].k"] = "残る"
    delete_item(app, "items", 0)
    assert notifications(app) == ["[INFO] 項目 0 を削除しました"]
    assert app.app_state["edit_buffer"] == {"id": "new_item_1", "items[0].k": "残る"}


def test_delete_confirmation_after_leaving_add_mode(app, json_file, other_file):
    open_file(app, json_file)
    press_add(app)
    press_icon(app, ft.Icons.CLOSE, "name")
    app.client.run(app.on_file_selected(str(other_file)))
    form = app.ui_controls["detail_form_column"].controls
    answer(app, "はい")
    assert app.ui_controls["detail_form_column"].controls is form


def test_move_mode_explains_why_editing_is_blocked(app, json_file):
    open_file(app, json_file)
    set_checkbox(app, app.lock_checkbox, False)
    select(app, "a")
    message, = notifications(app)
    assert message.startswith("[WARNING] 移動モード中は編集できません。")


SKIPPED = "[WARNING] 別のファイルを開く操作をしたため、保存しませんでした"


def test_save_shortcut_while_opening_another_file(app, json_file, other_file, monkeypatch):
    open_file(app, json_file)
    edit(app, "a", name="Alicia")
    before = other_file.read_bytes()
    app.app_state["is_dirty"] = False  # 「破棄して開く」と答えた後と同じく、確認せずに開く
    with paused(app, monkeypatch, other_file):
        press_save(app)
        assert notifications(app) == [SKIPPED]

    assert read(json_file) == RECORDS
    assert other_file.read_bytes() == before
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)


def test_save_as_after_opening_another_file(app, json_file, other_file):
    """保存先を選んでいる間に、別のファイルを開く"""
    copy = json_file.with_name("copy.json")
    open_file(app, json_file)
    app.client.answers["save_file"] = app.client.WAIT
    saving = app.client.start(app.ui_controls["save_button"], "click")
    choose = app.client.reply
    open_file(app, other_file)
    choose(str(copy))
    app.client.run(saving)

    assert notifications(app) == [SKIPPED]
    assert not copy.exists()
    assert app.app_state["current_file"] == str(other_file)


def test_save_as_suggests_the_file_being_opened(app, json_file, other_file, monkeypatch):
    open_file(app, json_file)
    with paused(app, monkeypatch, other_file):
        button = app.client.start(app.ui_controls["save_button"], "click")
        assert app.client.called("save_file") == []
    app.client.run(button)
    assert [call["file_name"] for call in app.client.called("save_file")] == ["other.json"]


def test_save_confirmation_is_only_for_the_file_it_was_opened_for(app, json_file, other_file):
    open_file(app, json_file)
    app.app_state["node_deleted_since_last_save"] = True
    press_save(app)
    open_file(app, other_file)
    confirm, = buttons(app.page.overlay, "保存する")
    app.client.fire(confirm, "click")

    assert notifications(app) == [SKIPPED]
    assert read(json_file) == RECORDS


def test_open_another_file_right_after_saving(app, json_file, other_file):
    """保存の操作が終わらないうちに、別のファイルを開く操作が届く"""
    open_file(app, json_file)
    edit(app, "a", name="Alicia")
    saving = app.client.send(app.page, "keyboard_event", KEY_S)
    opening = app.client.send(open_button(app, other_file), "click")
    app.client.run(saving)
    app.client.run(opening)

    assert app.client.dialogs() == []
    assert read(json_file) == [{**RECORDS[0], "name": "Alicia"}, RECORDS[1]]
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)
    assert app.page.title == "FleDjSON - other.json"


def test_last_opened_file_stays_open(app, json_file, other_file, monkeypatch):
    with paused(app, monkeypatch, json_file):
        second = app.client.start(open_button(app, other_file), "click")
    app.client.run(second)
    assert app.app_state["current_file"] == str(other_file)
    assert app.app_state["raw_data"] == read(other_file)
    assert app.ui_controls["loading_indicator"].visible is False


NUMBERED = [{"id": f"item_{number}", "name": name} for number, name in enumerate(["Alice", "Bob", "Carol"], start=1)]
NESTED = {"title": "t", "rows": [{"name": "Alice"}, {"name": "Bob"}, {"name": "Carol"}]}


def tree_rows(app):
    """ツリーの行をノードのIDごとに返す"""
    rows = walk(app.ui_controls["tree_view"].controls)
    return {row.data: row for row in rows if isinstance(row, ft.Container) and isinstance(row.content, ft.Row) and row.content.key}


def select(app, node_id):
    app.client.fire(tree_rows(app)[node_id], "click")


def fields(app):
    """フォームに出ている入力欄をキーパスごとに返す"""
    controls = walk(app.ui_controls["detail_form_column"].controls)
    return {field.data["path"]: field for field in controls if isinstance(field, ft.TextField) and field.data}


def type_text(app, path, text):
    app.client.type(fields(app)[path], text)


def click(app, label):
    """フォームに出ているボタンを押す"""
    app.client.fire(buttons(app.ui_controls["detail_form_column"].controls, label)[0], "click")


def delete_selected(app):
    click(app, "ノードを削除")
    click(app, "削除")


def add_node(app, **values):
    press_add(app)
    for path, text in values.items():
        type_text(app, path, text)
    click(app, "ノードを追加")


def drop(app, node_id, place):
    """node_idの行を、placeで表す場所に落とす"""
    tree = list(walk(app.ui_controls["tree_view"].controls))
    dragged, = [c for c in tree if isinstance(c, ft.Draggable) and c.data == node_id]
    target, = [c for c in tree if isinstance(c, ft.DragTarget) and c.data == place]
    position = {"x": 0, "y": 0}
    app.client.fire(target, "will_accept", {"accept": True, "src_id": dragged._i})
    app.client.fire(target, "accept", {"src_id": dragged._i, "l": position, "g": position})


def drag(app, node_id, before):
    """移動ロックを外し、node_idの行をbeforeの行の前に落とす"""
    set_checkbox(app, app.lock_checkbox, False)
    drop(app, node_id, {"target_type": "sibling", "before_id": before})
    set_checkbox(app, app.lock_checkbox, True)


def search(app, text):
    field = app.managers["search_manager"].search_field
    app.client.session.apply_patch(field._i, {"value": text})
    typing = app.client.start(field, "change", text)
    app.client.advance(0.2)
    app.client.run(typing)


def press_next(app):
    """次の検索結果へ移動する"""
    app.client.fire(app.managers["search_manager"].next_button, "click")


def save_buttons(app):
    """詳細フォームの「変更を反映」と「キャンセル」を押せるかどうか"""
    return [not app.ui_controls[f"detail_{name}_button"].disabled for name in ("save", "cancel")]


@pytest.mark.parametrize("searched", [False, True])
def test_edit_after_adding_node(app, json_file, searched):
    open_file(app, json_file)
    if searched:
        search(app, "a")
    add_node(app, id="c", name="Carol")
    assert app.app_state["selected_node_id"] == "c"
    assert save_buttons(app) == [False, False]
    assert app.managers["search_manager"].result_counter.value == ("2/2" if searched else "0件")

    added = {"id": "c", "children": []}
    for name in ("Caroline", "Carolina"):
        type_text(app, "name", name)
        assert save_buttons(app) == [True, True]
        press_save(app)
        assert read(json_file) == [*RECORDS, {**added, "name": name}]
        assert save_buttons(app) == [False, False]

    delete_selected(app)
    app.save_file_directly(str(json_file))
    assert read(json_file) == RECORDS
    assert not any(notification.startswith("[ERROR]") for notification in notifications(app))


def test_edit_after_changing_id(app, json_file):
    renamed = [{**RECORDS[0], "children": ["c"]}, {**RECORDS[1], "id": "c"}]
    open_file(app, json_file)
    select(app, "b")
    type_text(app, "id", "c")
    press_save(app)
    assert read(json_file) == renamed

    type_text(app, "name", "Bobby")
    click(app, "取り消し")
    assert fields(app)["name"].value == "Bob"
    assert save_buttons(app) == [False, False]

    type_text(app, "name", "Bobby")
    press_save(app)
    assert read(json_file) == [renamed[0], {**renamed[1], "name": "Bobby"}]

    delete_selected(app)
    app.save_file_directly(str(json_file))
    assert read(json_file) == [{**RECORDS[0], "children": []}]
    assert not any(notification.startswith("[ERROR]") for notification in notifications(app))


@pytest.mark.parametrize("typed_before_drag", [False, True])
def test_edit_after_renumbering(app, json_file, typed_before_drag):
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "item_3")
    if typed_before_drag:
        type_text(app, "name", "途中")
    drag(app, "item_3", before="item_1")
    type_text(app, "name", "Caroline")
    press_save(app)

    names = ["Caroline", "Alice", "Bob"]
    assert read(json_file) == [{**record, "name": name} for record, name in zip(NUMBERED, names)]


def test_delete_after_renumbering(app, json_file):
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "item_3")
    drag(app, "item_3", before="item_1")
    delete_selected(app)
    app.save_file_directly(str(json_file))

    assert [record["name"] for record in read(json_file)] == ["Alice", "Bob"]
    assert app.app_state["selected_node_id"] is None
    assert fields(app) == {}


def test_edit_after_moving_nested_data(app, json_file):
    json_file.write_text(json.dumps(NESTED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "root.rows[2]")
    drag(app, "root.rows[2]", before="root.rows[0]")
    type_text(app, "name", "Caroline")
    press_save(app)
    assert read(json_file) == {"title": "t", "rows": [{"name": "Caroline"}, {"name": "Alice"}, {"name": "Bob"}]}


def test_edit_part_of_record_after_renumbering(app, json_file):
    """レコードの内側の要素を開いたまま、レコードを並べ替える"""
    records = [{"id": str(number), "profile": {"name": name, "contact": {"email": name}}} for number, name in ((1, "Alice"), (2, "Bob"))]
    json_file.write_text(json.dumps(records), encoding="utf-8")
    open_file(app, json_file)
    select(app, "2.profile")
    drag(app, "2", before="1")
    assert app.app_state["selected_node_id"] == "1.profile"
    assert fields(app)["name"].value == "Bob"

    type_text(app, "name", "Bobby")
    press_save(app)
    assert [record["profile"]["name"] for record in read(json_file)] == ["Bobby", "Alice"]


def test_selected_part_of_nested_data_after_moving(app, json_file):
    rows = [{"k": 1, "matrix": [["Alice"], ["x"]]}, {"k": 2, "matrix": [["Bob"], ["y"]]}]
    json_file.write_text(json.dumps({"rows": rows}), encoding="utf-8")
    open_file(app, json_file)
    select(app, "root.rows[1].matrix")
    drag(app, "root.rows[1]", before="root.rows[0]")
    assert app.app_state["selected_node_id"] == "root.rows[0].matrix"
    assert app.app_state["data_map"]["root.rows[0].matrix"] == [["Bob"], ["y"]]


def test_renumbering_does_not_mix_up_similar_ids(app, json_file):
    """内側の要素のIDと同じ形のIDを持つレコードがあっても、取り違えない"""
    profile = {"name": "p", "contact": {"email": "e"}}
    records = [{"id": "1", "profile": profile}, {"id": "2", "profile": profile}, {"id": "2.profile", "profile": None}]
    json_file.write_text(json.dumps(records), encoding="utf-8")
    open_file(app, json_file)
    select(app, "2.profile")
    drag(app, "2", before="1")
    assert app.app_state["selected_node_id"] == "2.profile"
    data_map = app.app_state["data_map"]
    assert all(data_map[record["id"]] is record for record in app.app_state["raw_data"])


@pytest.mark.parametrize("typed_before_drag", [False, True])
def test_edit_parent_form_after_moving_its_children(app, json_file, typed_before_drag):
    """親のフォームに並ぶ子の欄が、移動後の並びに合うこと"""
    children = [{"id": "x", "name": "Alice"}, {"id": "y", "name": "Bob"}, {"id": "z", "name": "Carol"}]
    json_file.write_text(json.dumps([{"id": "p", "name": "P", "children": children}]), encoding="utf-8")
    open_file(app, json_file)
    select(app, "p")
    if typed_before_drag:
        type_text(app, "children[2].name", "Caroline")
    drag(app, "z", before="x")
    assert fields(app)["children[1].name"].value == "Alice"
    type_text(app, "children[1].name", "Alicia")
    press_save(app)
    names = {child["id"]: child["name"] for child in read(json_file)[0]["children"]}
    assert names == {"x": "Alicia", "y": "Bob", "z": "Caroline" if typed_before_drag else "Carol"}


def test_form_and_tree_follow_drag(app, json_file):
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "item_3")
    drag(app, "item_3", before="item_1")
    assert fields(app)["id"].value == "item_1"
    labels = [next(c.value for c in walk([row]) if isinstance(c, ft.Text)) for row in tree_rows(app).values()]
    assert [name for label in labels for name in ("Alice", "Bob", "Carol") if name in label] == ["Carol", "Alice", "Bob"]


def test_drag_after_typing_id(app, json_file):
    """入力中のIDを確定してから移動する。確定できなければ移動しない"""
    open_file(app, json_file)
    app.app_state["auto_renumber_enabled"] = False
    select(app, "b")
    type_text(app, "id", "a")
    drag(app, "b", before="a")
    assert notifications(app) == ["[ERROR] ID 'a' は既に使用されています"]
    assert app.app_state["raw_data"] == RECORDS
    assert app.app_state["edit_buffer"] == {"id": "a"}

    type_text(app, "id", "c")
    drag(app, "b", before="a")
    press_save(app)
    assert read(json_file) == [{**RECORDS[1], "id": "c"}, {**RECORDS[0], "children": []}]


def test_drag_while_adding_node(app, json_file):
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    press_add(app)
    type_text(app, "name", "Dave")
    drag(app, "item_3", before="item_1")
    assert fields(app)["name"].value == "Dave"
    click(app, "ノードを追加")
    assert [record["name"] for record in app.app_state["raw_data"]] == ["Carol", "Alice", "Bob", "Dave"]


def test_select_same_id_after_opening_file(app, json_file, other_file):
    other_file.write_text('[{"id": "b", "name": "Other"}]', encoding="utf-8")
    for path, name in ((json_file, "Bob"), (json_file, "Bob"), (other_file, "Other")):
        open_file(app, path)
        assert app.app_state["selected_node_id"] is None
        select(app, "b")
        assert fields(app)["name"].value == name


def test_edit_second_search_result(app, json_file):
    json_file.write_text(json.dumps(NESTED), encoding="utf-8")
    open_file(app, json_file)
    search(app, "o")
    counter = app.managers["search_manager"].result_counter
    assert (app.app_state["selected_node_id"], counter.value) == ("root.rows[1]", "1/2")
    press_next(app)
    assert (app.app_state["selected_node_id"], counter.value) == ("root.rows[2]", "2/2")

    for name in ("Caroline O", "Carolina O"):
        type_text(app, "name", name)
        press_save(app)
        assert read(json_file)["rows"] == [{"name": "Alice"}, {"name": "Bob"}, {"name": name}]
        assert (app.app_state["selected_node_id"], counter.value) == ("root.rows[2]", "2/2")

    # 保存する前にほかのノードを動かしても、入力は消えない
    type_text(app, "name", "Carol")
    drag(app, "root.rows[1]", before="root.rows[0]")
    press_save(app)
    assert read(json_file)["rows"] == [{"name": "Bob"}, {"name": "Alice"}, {"name": "Carol"}]


def test_search_follows_changes(app, json_file):
    """表示する検索結果のIDが、変更後のノードを指すこと"""
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    manager = app.managers["search_manager"]

    def found(text):
        search(app, text)
        return [(result["id"], app.app_state["data_map"][result["id"]]["name"]) for result in manager.search_results]

    assert found("carol") == [("item_3", "Carol")]
    drag(app, "item_3", before="item_1")
    assert found("carol") == [("item_1", "Carol")]
    assert fields(app)["name"].value == "Carol"

    type_text(app, "id", "x")
    press_save(app)
    assert found("carol") == [("x", "Carol")]

    # 削除した後に、ほかの検索結果を勝手に開かない
    assert found("o") == [("item_3", "Bob"), ("x", "Carol")]
    press_next(app)
    delete_selected(app)
    assert [result["id"] for result in manager.search_results] == ["item_3"]
    assert app.app_state["selected_node_id"] is None
    assert (manager.result_counter.value, manager.next_button.disabled) == ("0/1", False)


@pytest.mark.parametrize("text, count", [("o", 2), ("Alice", 1), ("なし", 0)])
def test_search_opens_first_result(app, json_file, text, count):
    json_file.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    search(app, text)
    manager = app.managers["search_manager"]
    assert len(manager.search_results) == count
    assert manager.prev_button.disabled is True
    assert manager.next_button.disabled is (count < 2)
    if count:
        assert app.app_state["selected_node_id"] == manager.search_results[0]["id"]


def test_add_list_item_to_second_search_result(app, json_file):
    records = [{"id": "a", "tags": ["x"]}, {"id": "b", "tags": ["x"]}]
    json_file.write_text(json.dumps(records), encoding="utf-8")
    open_file(app, json_file)
    search(app, "x")
    press_next(app)
    add_item(app, "tags")
    assert save_buttons(app) == [True, True]
    type_text(app, "tags[1]", "y")
    press_save(app)
    assert read(json_file) == [records[0], {"id": "b", "tags": ["x", "y"]}]

    delete_item(app, "tags", 0)
    assert save_buttons(app) == [True, True]
    press_save(app)
    assert read(json_file) == [records[0], {"id": "b", "tags": ["y"]}]


@pytest.mark.parametrize("leave", ["select", "search", "add"])
def test_input_is_kept_when_leaving_node(app, json_file, leave):
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "name", "Alicia")
    if leave == "select":
        select(app, "b")
    elif leave == "search":
        search(app, "Bob")
    else:
        press_add(app)
        assert app.app_state["selected_node_id"] is None
        press_add(app)
    assert save_buttons(app) == [False, False]
    assert app.app_state["raw_data"] == [{**RECORDS[0], "name": "Alicia"}, RECORDS[1]]
    if leave != "add":
        assert fields(app)["name"].value == "Bob"
    search(app, "Alicia")
    assert fields(app)["name"].value == "Alicia"
    press_save(app)
    assert read(json_file) == app.app_state["raw_data"]


def test_input_in_abandoned_add_form_is_discarded(app, json_file):
    open_file(app, json_file)
    press_add(app)
    type_text(app, "name", "Carol")
    press_add(app)
    assert save_buttons(app) == [False, False]
    press_add(app)
    type_text(app, "name", "Carol")
    select(app, "a")
    assert fields(app)["name"].value == "Alice"
    press_save(app)
    assert read(json_file) == RECORDS


@pytest.mark.parametrize("leave", ["select", "search", "add"])
def test_node_stays_open_while_input_is_invalid(app, json_file, leave):
    open_file(app, json_file)
    select(app, "b")
    type_text(app, "id", "a")
    {"select": lambda: select(app, "a"), "search": lambda: search(app, "Alice"), "add": lambda: press_add(app)}[leave]()
    assert notifications(app)[-1] == "[ERROR] ID 'a' は既に使用されています"
    assert app.app_state["selected_node_id"] == "b" and not app.app_state["add_mode"]
    assert fields(app)["id"].value == "a"
    assert app.app_state["raw_data"] == RECORDS


@pytest.mark.parametrize("action", ["select", "drag"])
def test_tree_changed_by_pending_edit(app, json_file, action):
    """入力の確定でツリーのIDがずれるときは、別の項目を開いたり動かしたりしない"""
    json_file.write_text(json.dumps(NESTED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "root")
    delete_item(app, "rows", 0)
    if action == "select":
        select(app, "root.rows[1]")
    else:
        drag(app, "root.rows[2]", before="root.rows[1]")
    assert app.app_state["raw_data"]["rows"] == [{"name": "Bob"}, {"name": "Carol"}]
    assert app.app_state["selected_node_id"] == "root"
    assert notifications(app)[-1].endswith("もう一度操作してください")
    assert fields(app)["rows[0].name"].value == "Bob"
    select(app, "root.rows[1]")
    assert fields(app)["name"].value == "Carol"


def test_added_node_opens_even_in_move_mode(app, json_file):
    open_file(app, json_file)
    press_add(app)
    type_text(app, "id", "c")
    set_checkbox(app, app.lock_checkbox, False)
    click(app, "ノードを追加")
    assert app.app_state["add_mode"] is False
    assert app.app_state["selected_node_id"] == "c"
    assert fields(app)["id"].value == "c"


def test_leftover_input_is_not_carried_to_next_node(app, json_file):
    open_file(app, json_file)
    select(app, "a")
    # 保存の途中で入力された文字は、未保存の印がないまま残ることがある
    app.app_state["edit_buffer"]["name"] = "Alicia"
    select(app, "b")
    assert fields(app)["name"].value == "Bob"
    type_text(app, "id", "c")
    press_save(app)
    assert [record["name"] for record in read(json_file)] == ["Alice", "Bob"]


LISTS = [{"id": "a", "items": [{"name": name, "tags": [f"{name}-tag"]} for name in ("x", "y", "z")], "info": {"tags": ["p", "q"]}, "matrix": [["m1", "m2"], ["n1", "n2"]]}]


@pytest.fixture
def lists(app, json_file):
    """リストを含むレコードを開く"""
    json_file.write_text(json.dumps(LISTS), encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")


def test_delete_list_item_after_editing_later_item(app, json_file, lists):
    type_text(app, "items[2].name", "Z")
    delete_item(app, "items", 0)
    assert [fields(app)[f"items[{index}].name"].value for index in (0, 1)] == ["y", "Z"]
    type_text(app, "items[0].name", "Y")
    press_save(app)
    assert [(item["name"], item["tags"]) for item in read(json_file)[0]["items"]] == [("Y", ["y-tag"]), ("Z", ["z-tag"])]


@pytest.mark.parametrize("path", ["info.tags", "items[1].tags"])
def test_type_into_added_list_item(app, json_file, lists, path):
    add_item(app, path)
    index = len(app.app_state["edit_buffer"][path]) - 1
    type_text(app, f"{path}[{index}]", "new")
    add_item(app, path)
    assert fields(app)[f"{path}[{index}]"].value == "new"
    type_text(app, f"{path}[{index + 1}]", "newer")
    delete_item(app, path, 0)
    press_save(app)
    saved = app.managers["data_manager"].get_value_by_path(read(json_file)[0], path)
    assert saved[-2:] == ["new", "newer"] and len(saved) == index + 1


def test_cancel_restores_list(app, json_file, lists):
    add_item(app, "items")
    type_text(app, "items[0].name", "X")
    add_item(app, "items")
    delete_item(app, "items", 1)
    click(app, "取り消し")
    assert app.app_state["raw_data"] == LISTS
    assert fields(app)["items[0].name"].value == "x"
    press_save(app)
    assert read(json_file) == LISTS


def test_tree_follows_edited_children(app, json_file):
    records = [{"id": key, "name": key.upper(), "children": children} for key, children in (("a", ["b"]), ("b", []), ("c", []))]
    json_file.write_text(json.dumps(records), encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")
    delete_item(app, "children", 0)
    press_save(app)
    assert app.app_state["root_ids"] == ["a", "b", "c"]

    add_item(app, "children")
    type_text(app, "children[0]", "c")
    press_save(app)
    assert app.app_state["root_ids"] == ["a", "b"]
    assert app.app_state["children_map"]["a"] == ["c"]
    assert app.app_state["selected_node_id"] == "a"
    assert read(json_file)[0]["children"] == ["c"]


def test_save_as_without_backup_folder(app, json_file, tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    (tmp_path / "backup").write_text("フォルダではない", encoding="utf-8")
    target = folder / "target.json"
    target.write_text("[]", encoding="utf-8")
    open_file(app, json_file)
    save_as(app, target)
    assert read(target) == RECORDS
    assert any("バックアップを作成できませんでした" in text for text in notifications(app))


@pytest.mark.parametrize("change", ["typing", "applied", "deleted"])
@pytest.mark.parametrize("label", ["キャンセル", "破棄して開く"])
def test_open_file_asks_before_discarding_changes(app, json_file, tmp_path, change, label):
    other = tmp_path / "other.json"
    other.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")
    if change == "deleted":
        delete_selected(app)
    else:
        type_text(app, "name", "Alicia")
        if change == "applied":
            click(app, "変更を反映")
    before = json.dumps(app.app_state["raw_data"])
    open_file(app, other)
    assert json.dumps(app.app_state["raw_data"]) == before
    answer(app, label)
    if label == "キャンセル":
        assert json.dumps(app.app_state["raw_data"]) == before
        assert app.app_state["current_file"] == str(json_file)
    else:
        assert app.app_state["raw_data"] == NUMBERED


def test_open_file_without_asking_after_saving(app, json_file, tmp_path):
    other = tmp_path / "other.json"
    other.write_text(json.dumps(NUMBERED), encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "name", "Alicia")
    press_save(app)
    open_file(app, other)
    assert app.client.dialogs() == []
    assert app.app_state["raw_data"] == NUMBERED


def test_failed_open_keeps_changes_unsaved(app, json_file, tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "name", "Alicia")
    click(app, "変更を反映")
    open_file(app, broken)
    answer(app, "破棄して開く")
    assert app.app_state["raw_data"][0]["name"] == "Alicia"
    assert app.managers["data_manager"].has_unsaved_data()


@pytest.mark.parametrize("name", sorted(path.name for path in Path("docs/examples").glob("*.json")))
def test_viewing_is_not_a_change(app, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(Path("docs/examples", name).read_bytes())
    open_file(app, path)
    for node_id in list(app.app_state["data_map"])[:10]:
        select(app, node_id)
    press_add(app)
    press_add(app)
    open_file(app, path)
    assert app.client.dialogs() == []


def test_redrawing_form_does_not_change_buffered_list(app, lists):
    add_item(app, "matrix")
    type_text(app, "matrix[0]", '["typed"]')
    add_item(app, "info.tags")
    assert app.app_state["edit_buffer"]["matrix"][0] == ["m1", "m2"]
    assert fields(app)["matrix[0]"].value == '["typed"]'


def close_window(app):
    app.client.fire(app.page.window, "event", {"type": "close"})


def closed(app):
    """アプリがウィンドウを閉じた回数"""
    return len(app.client.called("destroy"))


def change_records(app, change):
    """ファイルに保存していない状態を作る"""
    select(app, "a")
    if change == "typing":
        type_text(app, "name", "Alicia")
    elif change == "applied":
        type_text(app, "name", "Alicia")
        click(app, "変更を反映")
    elif change == "deleted":
        delete_selected(app)
    else:
        press_add(app)
        type_text(app, "name", "Carol")


@pytest.mark.parametrize("change", ["typing", "applied", "deleted", "adding"])
def test_close_window_asks_before_discarding_changes(app, json_file, change):
    open_file(app, json_file)
    change_records(app, change)
    before = json.dumps(app.app_state["raw_data"]), dict(app.app_state["edit_buffer"])

    close_window(app)
    assert closed(app) == 0
    answer(app, "キャンセル")
    assert closed(app) == 0
    assert (json.dumps(app.app_state["raw_data"]), app.app_state["edit_buffer"]) == before

    close_window(app)
    answer(app, "保存せずに閉じる")
    assert closed(app) == 1
    assert read(json_file) == RECORDS


@pytest.mark.parametrize("state", ["no_file", "opened", "saved"])
def test_close_window_without_asking(app, json_file, state):
    assert app.page.window.prevent_close is True
    if state != "no_file":
        open_file(app, json_file)
    if state == "saved":
        change_records(app, "typing")
        press_save(app)
    app.client.fire(app.page.window, "event", {"type": "moved"})
    assert closed(app) == 0
    close_window(app)
    assert app.client.dialogs() == []
    assert closed(app) == 1


def test_close_window_right_after_saving(app, json_file):
    """保存の操作が終わらないうちに、閉じる操作が届く"""
    open_file(app, json_file)
    change_records(app, "typing")
    saving = app.client.send(app.page, "keyboard_event", KEY_S)
    closing = app.client.send(app.page.window, "event", {"type": "close"})
    app.client.run(saving)
    app.client.run(closing)
    assert (app.client.dialogs(), closed(app)) == ([], 1)
    assert read(json_file)[0]["name"] == "Alicia"


def test_close_window_while_opening_file(app, json_file, other_file, monkeypatch):
    open_file(app, json_file)
    with paused(app, monkeypatch, other_file):
        close_window(app)
        assert closed(app) == 1


def test_close_window_with_unfinished_json(app, json_file):
    json_file.write_text(json.dumps([{"id": "a", "matrix": [[1]]}]), encoding="utf-8")
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "matrix[0]", "[1, 2")
    close_window(app)
    assert len(app.client.dialogs()) == 1
    assert closed(app) == 0


def test_close_window_even_if_check_fails(app, monkeypatch):
    monkeypatch.setattr(app.managers["data_manager"], "has_unsaved_data", MagicMock(side_effect=ValueError))
    close_window(app)
    answer(app, "保存せずに閉じる")
    assert closed(app) == 1


def test_only_one_discard_dialog_is_open(app, json_file, other_file):
    open_file(app, json_file)
    change_records(app, "typing")
    open_file(app, other_file)
    close_window(app)
    close_window(app)
    dialog, = app.client.dialogs()
    assert dialog.content.value == "ファイルに保存していない変更があります。保存せずに閉じますか？"


def test_unhandled_error_is_shown_without_stopping_the_app(app, json_file, monkeypatch):
    open_file(app, json_file)
    change_records(app, "typing")
    with monkeypatch.context() as patch:
        patch.setattr(app.managers["ui_state_manager"], "is_add_mode", MagicMock(side_effect=ValueError("想定外")))
        press_add(app)
    assert app.unhandled.pop().startswith("想定外\nTraceback")
    assert notifications(app) == ["[ERROR] エラーが発生しました: 想定外"]
    press_save(app)
    assert read(json_file)[0]["name"] == "Alicia"


def test_change_theme(app, json_file):
    open_file(app, json_file)
    items = [item for item in app.ui_controls["theme_button"].items if item.on_click]
    assert len(items) >= 3
    for item in items:
        app.client.fire(item, "click")
    select(app, "a")
    assert fields(app)["name"].value == "Alice"


def test_change_language(app, json_file):
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "name", "Alicia")
    set_checkbox(app, app.language_switch, True)
    button, = buttons(app.page.controls, ft.Icons.UPLOAD_FILE)
    assert button.content == "Select File"
    assert fields(app)["name"].value == "Alicia"
    press_save(app)
    assert read(json_file)[0]["name"] == "Alicia"


def test_fold_form_section(app, json_file, lists):
    panel = next(c for c in walk(app.ui_controls["detail_form_column"].controls) if isinstance(c, ft.ExpansionPanel))
    for expanded in (False, True):
        app.client.fire(panel.header, "click")
        assert panel.expanded is expanded


@pytest.mark.parametrize("action", ["button", "ctrl_s", "save_as"])
def test_only_apply_button_tells_how_to_save_the_file(app, json_file, tmp_path, action):
    open_file(app, json_file)
    select(app, "a")
    type_text(app, "name", "Alicia")
    before = json_file.read_text(encoding="utf-8")
    if action == "button":
        click(app, "変更を反映")
    elif action == "ctrl_s":
        press_save(app)
    else:
        save_as(app, tmp_path / "copy.json")
    assert any("ファイルへの保存は" in message for message in notifications(app)) is (action == "button")
    assert (json_file.read_text(encoding="utf-8") == before) is (action != "ctrl_s")


@pytest.mark.parametrize("selected", ["a", "b"])
@pytest.mark.parametrize("node_id, place", [
    ("a", {"target_type": "parent", "parent_id": "b"}),
    ("b", {"target_type": "parent", "parent_id": "b"}),
    ("a", {"target_type": "sibling", "before_id": "b"}),
])
def test_rejected_drop_clears_highlight(app, json_file, selected, node_id, place):
    """移動できない場所に落としたとき、落とす場所の強調が残らない"""
    data = [{"id": "a", "name": "Alice", "children": ["b"]}, {"id": "b", "name": "Bob", "children": []}]
    json_file.write_text(json.dumps(data), encoding="utf-8")
    open_file(app, json_file)
    select(app, selected)
    set_checkbox(app, app.lock_checkbox, False)

    def look():
        tree = walk(app.ui_controls["tree_view"].controls)
        return [(c.data, c.content.bgcolor, c.content.height) for c in tree if isinstance(c, ft.DragTarget)]

    before = look()
    drop(app, node_id, place)
    assert notifications(app)[-1].startswith("[ERROR]")
    assert app.app_state["raw_data"] == data
    assert look() == before
