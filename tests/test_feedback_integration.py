"""進捗表示と通知を担当するFeedbackManagerのテスト。"""
import threading
from unittest.mock import MagicMock

import flet as ft
import pytest

from error_handling import AppError, ErrorHandler
from feedback import FeedbackManager, OperationStatus, with_feedback


@pytest.fixture
def feedback():
    page = MagicMock(overlay=[])
    app_state = {}
    app_state["feedback_manager"] = FeedbackManager(app_state, {}, page)
    return app_state["feedback_manager"]


def run_timer():
    """最後に予約されたタイマーの処理を、待たずに実行する"""
    threading.Timer.call_args.args[1]()


def toast(feedback):
    icon, text, _ = feedback.ui_controls["toast_container"].content.controls
    return feedback.ui_controls["toast_container"].visible, text.value, icon.color


def test_controls_are_added_to_the_page(feedback):
    assert feedback.page.overlay == [
        feedback.ui_controls["detailed_loading_indicator"], feedback.ui_controls["toast_container"]
    ]


def test_operation_progress(feedback):
    indicator = feedback.ui_controls["detailed_loading_indicator"]
    feedback.register_operation("load", "読み込み", total_steps=4)
    assert (feedback.operations["load"]["status"], indicator.visible) == (OperationStatus.IDLE, False)

    feedback.start_operation("load", "開始")
    assert (feedback.operations["load"]["status"], indicator.visible) == (OperationStatus.LOADING, True)

    feedback.update_operation("load", 1, "途中")
    assert feedback.ui_controls["loading_progress"].value == 0.25
    assert feedback.ui_controls["loading_details"].value == "途中"

    feedback.update_operation("load", 10)
    assert feedback.operations["load"]["progress"] == 1.0

    feedback.complete_operation("load")
    assert feedback.operations["load"]["status"] == OperationStatus.SUCCESS
    run_timer()
    assert indicator.visible is False


def test_completion_without_message_shows_no_toast(feedback):
    feedback.register_operation("load", "読み込み")
    feedback.complete_operation("load")
    assert toast(feedback)[0] is False


def test_failed_operation_shows_toast(feedback):
    feedback.register_operation("load", "読み込み")
    feedback.error_operation("load", "壊れたファイルです")
    assert feedback.operations["load"]["status"] == OperationStatus.ERROR
    assert toast(feedback) == (True, "壊れたファイルです", ft.Colors.ERROR)


def test_toast_disappears(feedback):
    feedback.show_success("保存しました")
    assert toast(feedback) == (True, "保存しました", ft.Colors.GREEN)
    run_timer()
    assert toast(feedback)[0] is False


def test_cancel_button(feedback):
    on_cancel = MagicMock()
    feedback.register_operation("load", "読み込み", can_cancel=True, on_cancel=on_cancel)
    feedback.start_operation("load")
    button = feedback.ui_controls["cancel_operation_button"]
    assert button.visible is True

    button.on_click(None)
    on_cancel.assert_called_once_with()
    assert feedback.operations["load"]["status"] == OperationStatus.CANCELLED


@pytest.mark.parametrize("operation_id, reported", [("load", True), (None, False)])
def test_error_handler_reports_through_feedback(feedback, operation_id, reported):
    """操作に結び付くエラーだけを、その操作の失敗として知らせる"""
    feedback.register_operation("load", "読み込み")
    ErrorHandler(feedback.app_state, {}).handle_error(AppError("壊れたファイルです"), operation_id)
    assert (feedback.operations["load"]["status"] == OperationStatus.ERROR) is reported


class TestWithFeedback:
    class Worker:
        def __init__(self, app_state):
            self.app_state = app_state

        @with_feedback("変換", total_steps=2)
        def work(self, fail, update_progress=None):
            update_progress(1, "半分")
            if fail:
                raise ValueError("失敗")
            return "結果"

    def test_success(self, feedback):
        assert self.Worker(feedback.app_state).work(False) == "結果"
        operation, = feedback.operations.values()
        assert (operation["name"], operation["status"]) == ("変換", OperationStatus.SUCCESS)

    def test_exception_is_reported_and_raised(self, feedback):
        with pytest.raises(ValueError):
            self.Worker(feedback.app_state).work(True)
        operation, = feedback.operations.values()
        assert operation["status"] == OperationStatus.ERROR
        assert "失敗" in toast(feedback)[1]
