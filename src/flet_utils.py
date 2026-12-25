"""
flet_utils.py
Fletの部品を扱うための補助関数

Fletは、画面の操作をすべてイベントループのスレッドで1件ずつ処理する。部品のupdate()も
このスレッドで呼ぶ必要があるため、後で行う処理もthreadingではなくここの関数で予約する。
"""
import asyncio
from typing import Callable

import flet as ft


def is_mounted(control: ft.BaseControl) -> bool:
    """部品が画面に載っているかどうかを返す。載っていない部品のpageを参照すると例外になる"""
    try:
        return control.page is not None
    except RuntimeError:
        return False


def close_dialog(dialog: ft.AlertDialog) -> None:
    """指定したダイアログを閉じる。すでに閉じていれば何もしない"""
    if dialog.open:
        dialog.open = False
        dialog.update()


def run_later(page: ft.Page, seconds: float, action: Callable[[], None]) -> None:
    """画面の操作を止めずに待ってから、actionを実行する"""
    async def wait():
        await asyncio.sleep(seconds)
        action()

    page.run_task(wait)
