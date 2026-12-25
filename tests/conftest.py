"""
すべてのテストに共通する準備。

Fletは偽物に差し替えず、本物の部品を使う。偽物では、存在しない部品や引数を使っていても気付けない。
"""
import threading
from unittest.mock import MagicMock

import flet as ft
import pytest

from error_handling import ErrorHandler
from managers.settings_manager import SettingsManager
from translation import set_language


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """画面・ログファイル・利用者の設定に触れずに動くようにする"""
    # 画面に表示していない部品のupdate()は例外になる
    monkeypatch.setattr(ft.Control, "update", lambda self: None)
    # 通知を数秒後に消すタイマーが、テストの後に動かないようにする
    monkeypatch.setattr(threading, "Timer", MagicMock())
    monkeypatch.setattr(ErrorHandler, "configure_logger", lambda self: None)
    monkeypatch.setattr(SettingsManager, "_load_settings", lambda self: {})
    monkeypatch.setattr(SettingsManager, "save_settings", lambda self: None)
    set_language("ja")
