"""画面に出す通知のテスト。"""
import flet as ft
import pytest

from notification_system import NOTIFICATION_AREA, NotificationSystem


@pytest.fixture
def page(client):
    return client.page


def messages(client):
    """画面に出ている通知"""
    client.check_sent()
    areas = [control for control in client.page.overlay if control.data == NOTIFICATION_AREA]
    assert len(areas) <= 1
    return [notification.content.controls[0].value for area in areas for notification in area.controls]


def test_latest_result_replaces_older_one(client, page):
    # 呼び出すたびに新しいNotificationSystemが作られても、表示する場所は1つにまとまる
    NotificationSystem(page).show_success("1件目")
    NotificationSystem(page).show_info("2件目")
    assert messages(client) == ["[INFO] 2件目"]


def test_errors_and_warnings_are_not_hidden_by_success(client, page):
    system = NotificationSystem(page)
    system.show_error("失敗")
    system.show_warning("注意")
    system.show_error("失敗")
    system.show_success("保存")
    assert messages(client) == ["[WARNING] 注意", "[ERROR] 失敗", "[OK] 保存"]


@pytest.mark.parametrize("show, expected", [
    (lambda system: system.show_save_success("a.json"), "[OK] ファイルを保存しました: a.json"),
    (lambda system: system.show_save_success(), "[OK] ファイルを保存しました"),
    (lambda system: system.show_save_error("容量不足"), "[ERROR] 保存に失敗しました: 容量不足"),
    (lambda system: system.show_save_error(), "[ERROR] 保存に失敗しました: 不明なエラーが発生しました"),
])
def test_save_messages_have_no_placeholders(client, page, show, expected):
    show(NotificationSystem(page))
    assert messages(client) == [expected]


def test_close_button_removes_only_its_own_notification(client, page):
    system = NotificationSystem(page)
    system.show_error("残る")
    system.show_error("閉じる")
    button = page.overlay[0].controls[1].content.controls[1]
    client.fire(button, "click")
    assert messages(client) == ["[ERROR] 残る"]

    # すでに消えた通知のために画面を更新しない
    updates = len(client.updates)
    button.on_click(None)
    assert len(client.updates) == updates


def test_notifications_disappear_after_3_seconds(client, page):
    NotificationSystem(page).show_error("失敗")
    client.advance(1)
    NotificationSystem(page).show_success("保存")
    client.advance(1.9)
    assert messages(client) == ["[ERROR] 失敗", "[OK] 保存"]
    client.advance(0.2)
    assert messages(client) == ["[OK] 保存"]
    client.advance(1)
    assert messages(client) == []


def test_important_dialog(client, page):
    NotificationSystem(page).show_important_dialog("確認", "本文")
    dialog, = client.dialogs()
    client.fire(dialog.actions[0], "click")
    assert client.dialogs() == []


def test_failure_to_show_does_not_stop_the_caller(page, monkeypatch):
    def fail(*args):
        raise RuntimeError("画面が閉じられた")

    monkeypatch.setattr(ft.Page, "update", fail)
    NotificationSystem(page).show_success("保存")
    NotificationSystem(None).show_success("保存")
