"""
Fletの画面側の代わりをする部品。

ページや部品は本物を使い、画面に送られる内容だけを受け取って記録する。操作も、本物の画面と同じように
部品のイベントとして届ける。偽物のページでは、存在しない機能を使っていても気付けない。
"""
import asyncio
import dataclasses
from concurrent.futures import ThreadPoolExecutor

import flet as ft
import msgpack
from flet.controls.context import _context_page
from flet.messaging.connection import Connection
from flet.messaging.protocol import MessageAction, configure_encode_object_for_msgpack
from flet.messaging.session import Session
from flet.pubsub.pubsub_hub import PubSubHub


class Loop(asyncio.SelectorEventLoop):
    """待ち時間を実際には待たずに進められるイベントループ"""
    skipped = 0.0

    def time(self):
        return super().time() + self.skipped


class FakeClient(Connection):
    """1つのページを表示している画面"""
    WAIT = object()  # answersに入れると、replyを呼ぶまで返事をしない

    def __init__(self):
        super().__init__()
        self.loop = Loop()
        self.executor = ThreadPoolExecutor(1)
        self.pubsubhub = PubSubHub(self.loop, self.executor)
        self.answers = {}  # 画面側の機能の名前と、それが返す値
        self.calls = []  # 呼び出された画面側の機能の名前と引数
        self.updates = []  # 画面に送った変更
        self.session = Session(self)
        self.page = self.session.page
        _context_page.set(self.page)  # FilePickerなどは、作ったときのページに登録される
        self.session.apply_page_patch({"platform": "macos", "web": False})
        self.encode(self.session.get_page_patch())

    @staticmethod
    def encode(message):
        """送信用に変換する。画面に送れない値があれば例外になり、送れた内容は次の差分の基準になる"""
        msgpack.packb(message, default=configure_encode_object_for_msgpack(ft.BaseControl))

    def send_message(self, message):
        self.encode([message.action, message.body])
        if message.action == MessageAction.PATCH_CONTROL:
            self.updates.append(message.body.patch)
        elif message.action == MessageAction.INVOKE_METHOD:
            call = message.body
            self.calls.append((call.name, call.args))
            self.reply = lambda value: self.loop.call_soon(
                self.session.handle_invoke_method_results, call.control_id, call.call_id, value, None
            )
            if self.answers.get(call.name) is not self.WAIT:
                self.reply(self.answers.get(call.name))
        elif message.action == MessageAction.SESSION_CRASHED:
            raise AssertionError(f"処理されない例外で画面が止まる: {message.body.message}")

    def dialogs(self):
        """開いているダイアログの一覧"""
        return [dialog for dialog in self.page._dialogs.controls if dialog.open]

    def called(self, name):
        """画面側の機能が呼ばれたときの引数の一覧"""
        return [args for call, args in self.calls if call == name]

    def check_names(self):
        """存在しない属性に代入していないか確かめる。Fletは黙って受け付け、画面には何も反映しない"""
        for control in list(self.session.index.values()):
            known = {field.name for field in dataclasses.fields(control)}
            unknown = {name for name in vars(control) if not name.startswith("_")} - known
            assert not unknown, f"{type(control).__name__}にない属性: {unknown}"

    def check_sent(self):
        """変更した部品を、すべて画面に送ったか確かめる"""
        updates = len(self.updates)
        self.page.update()
        # 色を指定したボタンのstyleは、変更がなくてもFletが毎回作り直して送る
        unsent = [change for patch in self.updates[updates:] for change in patch[1:] if change[2] != "style"]
        assert unsent == [], f"画面に送っていない変更がある: {unsent}"

    def run(self, coroutine):
        """処理が終わるまで進める"""
        result = self.loop.run_until_complete(coroutine)
        self.settle()
        self.check_names()
        self.check_sent()
        return result

    def settle(self):
        """予約された処理のうち、待ち時間のないものを済ませる"""
        for _ in range(10):
            self.loop.run_until_complete(asyncio.sleep(0))

    def advance(self, seconds):
        """時間を進める"""
        self.settle()
        self.loop.skipped += seconds
        self.settle()

    def send(self, control, event, data=None):
        """操作を届けるだけで、まだ処理しない"""
        assert control.page is self.page, "画面にない部品は操作できない"
        assert not getattr(control, "disabled", False), "無効な部品は操作できない"
        return self.loop.create_task(self.session.dispatch_event(control._i, event, data))

    def start(self, control, event, data=None):
        """操作を始め、終わるのを待たずに返る"""
        task = self.send(control, event, data)
        self.settle()
        return task

    def type(self, field, text):
        """入力欄の文字を書き換える"""
        self.session.apply_patch(field._i, {"value": text})
        self.fire(field, "change", text)

    def fire(self, control, event, data=None):
        """操作をして、その処理が終わるまで進める"""
        self.run(self.send(control, event, data))

    def close(self):
        self.settle()
        tasks = asyncio.all_tasks(self.loop)
        for task in tasks:
            task.cancel()
        if tasks:
            self.loop.run_until_complete(asyncio.wait(tasks))
        self.executor.shutdown()
        self.loop.close()
