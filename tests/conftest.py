"""
すべてのテストに共通する準備。

Fletは偽物に差し替えず、本物の部品を使う。偽物では、存在しない部品や引数を使っていても気付けない。
"""
import flet as ft
import pytest

from error_handling import ErrorHandler
from flet_utils import is_mounted
from managers.settings_manager import SettingsManager
from tests.fake_client import FakeClient
from translation import set_language


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """ログファイル・利用者の設定に触れずに動くようにする"""
    monkeypatch.setattr(ErrorHandler, "configure_logger", lambda self: None)
    monkeypatch.setattr(SettingsManager, "_load_settings", lambda self: {})
    monkeypatch.setattr(SettingsManager, "save_settings", lambda self: None)
    set_language("ja")


@pytest.fixture
def client():
    """ページを表示している画面"""
    client = FakeClient()
    yield client
    client.close()


@pytest.fixture
def without_page(monkeypatch):
    """ページを使わずに部品だけを調べられるようにする。画面に載っていない部品のupdate()は例外になる"""
    update = ft.BaseControl.update
    monkeypatch.setattr(ft.BaseControl, "update", lambda self: update(self) if is_mounted(self) else None)
