"""画面に出す通知のテスト。"""
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import flet as ft
import pytest

import notification_system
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
    close = page.overlay[1].controls[1].content.controls[1].on_click
    close(None)
    assert messages(page) == ["[ERROR] 残る"]

    # すでに消えた通知のために画面を更新しない
    page.update.reset_mock()
    close(None)
    page.update.assert_not_called()


@pytest.fixture
def timer(monkeypatch):
    """通知を消すまでの待ち時間を、endを呼ぶまで進めない"""
    timer = SimpleNamespace(seconds=[], elapsed=threading.Event())

    def sleep(seconds):
        timer.seconds.append(seconds)
        timer.elapsed.wait(10)

    def end(page):
        timer.elapsed.set()
        deadline = time.monotonic() + 5
        while messages(page) and time.monotonic() < deadline:
            time.sleep(0.01)

    timer.end = end
    monkeypatch.setattr(notification_system, "time", SimpleNamespace(sleep=sleep))
    yield timer
    timer.elapsed.set()


def test_notifications_disappear_after_3_seconds(page, timer):
    NotificationSystem(page).show_error("失敗")
    NotificationSystem(page).show_success("保存")
    assert messages(page) == ["[ERROR] 失敗", "[OK] 保存"]
    timer.end(page)
    assert messages(page) == []
    assert timer.seconds == [3, 3]


def test_notification_shown_late_also_disappears(page, timer):
    send_to_screen = page.update.side_effect
    page.update.side_effect = RuntimeError("画面の更新に失敗")
    NotificationSystem(page).show_error("失敗")
    assert messages(page) == []

    page.update.side_effect = send_to_screen
    page.update()
    assert messages(page) == ["[ERROR] 失敗"]
    timer.end(page)
    assert messages(page) == []


class ReplaceOnlyArea:
    """中身の一覧を差し替えることはできるが、その場では書き換えられない置き場所"""
    data = NOTIFICATION_AREA
    _controls = ()
    controls = property(lambda self: self._controls, lambda self, value: setattr(self, "_controls", tuple(value)))


def test_list_on_screen_is_replaced_not_modified(page, timer):
    # Fletが画面との差を調べている途中で中身が変わると、画面と食い違ったままになる
    page.overlay.append(ReplaceOnlyArea())
    NotificationSystem(page).show_error("失敗")
    assert messages(page) == ["[ERROR] 失敗"]
    page.overlay[-1].controls[0].content.controls[1].on_click(None)
    assert messages(page) == []


def test_no_notification_is_lost_between_threads(page, timer):
    page.update.side_effect = None
    area = NotificationSystem(page).prepare()
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        threads = [
            threading.Thread(target=NotificationSystem(page).show_error, args=(str(i),)) for i in range(200)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        sys.setswitchinterval(interval)
    assert len(area.controls) == 200


def test_important_dialog(page):
    NotificationSystem(page).show_important_dialog("確認", "本文")
    dialog = page.open.call_args.args[0]
    dialog.actions[0].on_click(None)
    page.close.assert_called_once_with(dialog)


def test_failure_to_show_does_not_stop_the_caller(page):
    page.update.side_effect = RuntimeError("画面が閉じられた")
    NotificationSystem(page).show_success("保存")
    NotificationSystem(None).show_success("保存")
