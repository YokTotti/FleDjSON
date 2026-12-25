"""画面に出す通知のテスト。"""
import time
from unittest.mock import MagicMock

import flet as ft
import pytest

from notification_system import NOTIFICATION_AREA, NotificationSystem


@pytest.fixture
def page():
    page = MagicMock(spec_set=ft.Page, overlay=[ft.FilePicker()])
    page.update.shown = []

    def send_to_screen():
        areas = [control for control in page.overlay if control.data == NOTIFICATION_AREA]
        assert len(areas) <= 1
        page.update.shown = [
            notification.content.controls[0].value for area in areas for notification in area.controls
        ]

    page.update.side_effect = send_to_screen
    return page


def messages(page):
    """page.update()で最後に画面へ送った通知（追加しただけでは表示されない）"""
    return page.update.shown


def test_latest_result_replaces_older_one(page):
    # 呼び出すたびに新しいNotificationSystemが作られても、表示する場所は1つにまとまる
    NotificationSystem(page).show_success("1件目")
    NotificationSystem(page).show_info("2件目")
    assert messages(page) == ["[INFO] 2件目"]


def test_errors_and_warnings_are_not_hidden_by_success(page):
    system = NotificationSystem(page)
    system.show_error("失敗")
    system.show_warning("注意")
    system.show_error("失敗")
    system.show_success("保存")
    assert messages(page) == ["[WARNING] 注意", "[ERROR] 失敗", "[OK] 保存"]


@pytest.mark.parametrize("show, expected", [
    (lambda system: system.show_save_success("a.json"), "[OK] ファイルを保存しました: a.json"),
    (lambda system: system.show_save_success(), "[OK] ファイルを保存しました"),
    (lambda system: system.show_save_error("容量不足"), "[ERROR] 保存に失敗しました: 容量不足"),
    (lambda system: system.show_save_error(), "[ERROR] 保存に失敗しました: 不明なエラーが発生しました"),
])
def test_save_messages_have_no_placeholders(page, show, expected):
    show(NotificationSystem(page))
    assert messages(page) == [expected]


def test_close_button_removes_only_its_own_notification(page):
    system = NotificationSystem(page)
    system.show_error("残る")
    system.show_error("閉じる")
    page.overlay[1].controls[1].content.controls[1].on_click(None)
    assert messages(page) == ["[ERROR] 残る"]


def test_notification_disappears(page):
    NotificationSystem(page)._show_overlay_notification("消える", ft.Colors.GREEN, duration=0)
    deadline = time.monotonic() + 5
    while messages(page) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert messages(page) == []


def test_important_dialog(page):
    NotificationSystem(page).show_important_dialog("確認", "本文")
    dialog = page.open.call_args.args[0]
    dialog.actions[0].on_click(None)
    page.close.assert_called_once_with(dialog)


def test_failure_to_show_does_not_stop_the_caller(page):
    page.update.side_effect = RuntimeError("画面が閉じられた")
    NotificationSystem(page).show_success("保存")
    NotificationSystem(None).show_success("保存")
