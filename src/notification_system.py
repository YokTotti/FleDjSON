#!/usr/bin/env python3
"""
FleDjSONの通知システム

画面への通知は、FeedbackManagerのトーストを除いてここを通す。Flet 0.28では、page.snack_barや
page.dialogに代入しても画面に渡されず、何も表示されない。
"""

import flet as ft
import threading
import time
from typing import Optional
from logging_config import get_logger
from translation import t

logger = get_logger(__name__)

# overlayの中から、通知を並べる場所を見つけるための目印
NOTIFICATION_AREA = "fledjson_notifications"

# 通知は複数のスレッドから出され、消される。一覧の変更が重なって、通知が消えたり戻ったりするのを防ぐ
_lock = threading.Lock()


class NotificationSystem:
    """画面の左上に、数秒で消える通知を表示する"""
    
    def __init__(self, page: Optional[ft.Page]):
        self.page = page
    
    def prepare(self) -> ft.Column:
        """
        通知を並べる場所を返す。なければ画面に追加する
        
        画面を表示した後に追加すると、別スレッドの画面更新と重なったときに以後の更新がすべて失敗する。
        そのため、アプリの起動時に一度呼んでおく。
        """
        area = next((c for c in self.page.overlay if c.data == NOTIFICATION_AREA), None)
        if area is None:
            area = ft.Column(data=NOTIFICATION_AREA, spacing=0, tight=True)
            self.page.overlay.append(area)
        return area
    
    def show_save_success(self, filename: str = None):
        """保存成功通知"""
        if filename:
            message = t("notification.file_saved").format(filename=filename)
        else:
            message = t("notification.file_save_success")
        
        self.show_success(message)
    
    def show_save_error(self, error_message: str = None):
        """保存エラー通知"""
        self.show_error(t("error.save_failed").format(error=error_message or t("error.unknown_error")))
    
    def show_ctrl_s_save(self):
        """Ctrl+S保存成功通知"""
        self._show_overlay_notification(f"[OK] {t('notification.ctrl_s_save')}", ft.Colors.GREEN_700)
    
    def show_info(self, message: str):
        """情報通知"""
        self._show_overlay_notification(f"[INFO] {message}", ft.Colors.BLUE_700)
    
    def show_warning(self, message: str):
        """警告通知"""
        self._show_overlay_notification(f"[WARNING] {message}", ft.Colors.ORANGE_700, keep=True)
    
    def show_error(self, message: str):
        """エラー通知"""
        self._show_overlay_notification(f"[ERROR] {message}", ft.Colors.RED_700, keep=True)
    
    def show_success(self, message: str):
        """成功通知"""
        self._show_overlay_notification(f"[OK] {message}", ft.Colors.GREEN_700)
    
    def show_important_dialog(self, title: str, message: str):
        """重要な通知はダイアログで表示"""
        dialog = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[ft.TextButton("OK", on_click=lambda e: self.page.close(dialog))]
        )
        self.page.open(dialog)
        print(f"Important dialog: {title} - {message}")
    
    def _show_overlay_notification(self, message: str, bgcolor: ft.Colors, duration: int = 3, keep: bool = False):
        """
        通知を表示し、一定時間後に消す
        
        Args:
            message: 表示する文
            bgcolor: 背景色
            duration: 表示する秒数
            keep: Trueなら、後から来た通知で置き換えずに並べて表示する（エラーと警告）
        """
        if not self.page:
            logger.warning(f"画面がないため通知を表示できません: {message}")
            return
        
        notification = self._build_notification(message, bgcolor, keep)
        try:
            with _lock:
                area = self.prepare()
                # 成功などの通知は最新の1件だけにする。エラーと警告は、直後の成功通知で見えなくならないように残す
                kept = [c for c in area.controls if c.data["keep"] and c.data["message"] != message]
                # 画面更新の途中かもしれないので、表示中のリストは変更せず、新しいリストに替える
                area.controls = [*kept, notification]
            self.page.update()
        except Exception as ex:
            # 通知を出せなくても、保存などの処理は続ける。後の画面更新で表示されることがあるため、消す予約はする
            logger.error(f"通知を表示できませんでした: {message} ({ex})")
        
        def auto_remove():
            time.sleep(duration)
            self._remove_notification(notification)
        
        threading.Thread(target=auto_remove, daemon=True).start()
    
    def _build_notification(self, message: str, bgcolor: ft.Colors, keep: bool) -> ft.Container:
        """通知1件分の部品を作る"""
        notification = ft.Container(
            content=ft.Row([
                ft.Text(message, color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD, expand=True),
                ft.IconButton(
                    ft.Icons.CLOSE,
                    icon_color=ft.Colors.WHITE,
                    icon_size=16,
                    tooltip=t("dialog.close"),
                    on_click=lambda e: self._remove_notification(notification)
                )
            ], spacing=5),
            bgcolor=bgcolor,
            padding=ft.padding.symmetric(horizontal=15, vertical=10),
            border_radius=8,
            margin=ft.margin.all(10),
            data={"keep": keep, "message": message},
            width=450,
            shadow=ft.BoxShadow(
                spread_radius=1,
                blur_radius=8,
                color=ft.Colors.with_opacity(0.4, ft.Colors.BLACK),
            ),
            animate_opacity=300
        )
        return notification
    
    def _remove_notification(self, notification: ft.Container):
        """通知を削除"""
        try:
            with _lock:
                area = self.prepare()
                if notification not in area.controls:
                    return
                area.controls = [c for c in area.controls if c is not notification]
            self.page.update()
        except Exception as ex:
            # 表示中にアプリを閉じた場合など
            logger.debug(f"通知を削除できませんでした: {ex}")

# Factory function for FleDjSON integration
def create_notification_system(page: ft.Page) -> NotificationSystem:
    """FleDjSON用通知システムのファクトリー関数"""
    return NotificationSystem(page)

# Legacy SnackBar API compatibility
def show_snackbar_compatible(page: ft.Page, message: str, bgcolor: ft.Colors = ft.Colors.GREEN):
    """
    従来のSnackBar APIと互換性を持つ関数
    FleDjSONの既存コードで簡単に置き換え可能
    """
    notification_system = NotificationSystem(page)
    notification_system._show_overlay_notification(message, bgcolor)

# Test function
def main(page: ft.Page):
    """テスト用メイン関数"""
    page.title = "FleDjSON Notification System"
    
    notification_system = create_notification_system(page)
    
    def test_save_success(e):
        notification_system.show_save_success("test-file.json")
    
    def test_ctrl_s(e):
        notification_system.show_ctrl_s_save()
    
    def test_error(e):
        notification_system.show_save_error("ディスク容量不足")
    
    def test_warning(e):
        notification_system.show_warning("未保存の変更があります")
    
    def test_info(e):
        notification_system.show_info("ファイルが正常に読み込まれました")
    
    def test_important(e):
        notification_system.show_important_dialog("重要な確認", "データが変更されています。保存しますか？")
    
    def test_legacy_api(e):
        show_snackbar_compatible(page, "従来API互換テスト", ft.Colors.PURPLE)
    
    page.add(
        ft.Column([
            ft.Text("FleDjSON通知システム", style=ft.TextThemeStyle.HEADLINE_MEDIUM),
            ft.Divider(),
            ft.ElevatedButton("保存成功", on_click=test_save_success, bgcolor=ft.Colors.GREEN),
            ft.ElevatedButton("Ctrl+S保存", on_click=test_ctrl_s, bgcolor=ft.Colors.GREEN_700),
            ft.ElevatedButton("保存エラー", on_click=test_error, bgcolor=ft.Colors.RED),
            ft.ElevatedButton("警告", on_click=test_warning, bgcolor=ft.Colors.ORANGE),
            ft.ElevatedButton("情報", on_click=test_info, bgcolor=ft.Colors.BLUE),
            ft.ElevatedButton("重要ダイアログ", on_click=test_important, bgcolor=ft.Colors.DEEP_ORANGE),
            ft.ElevatedButton("従来API互換", on_click=test_legacy_api, bgcolor=ft.Colors.PURPLE),
        ], spacing=10)
    )

if __name__ == "__main__":
    ft.app(target=main)
