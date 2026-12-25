"""イベントを介したマネージャー同士の連携を確認するテスト。"""
import threading

import pytest

from error_handling import AppError, ErrorCategory, ErrorHandler
from event_hub import EventHub, EventPriority, EventType
from event_integration import setup_error_event_listeners
from managers.event_aware_manager import EventAwareManager


@pytest.fixture
def hub():
    hub = EventHub()
    yield hub
    hub.stop()


class TestEventHub:
    def test_only_subscribers_of_the_type_are_called(self, hub):
        loaded, saved = [], []
        hub.subscribe(EventType.DATA_LOADED, loaded.append)
        hub.subscribe(EventType.DATA_SAVED, saved.append)
        hub.publish(EventType.DATA_LOADED, {"file": "a.json"}, source="test")

        assert [(event.data, event.source) for event in loaded] == [({"file": "a.json"}, "test")]
        assert saved == []

    def test_same_callback_is_registered_once(self, hub):
        events = []
        callback = events.append
        hub.subscribe(EventType.DATA_LOADED, callback)
        hub.subscribe(EventType.DATA_LOADED, callback)
        hub.publish(EventType.DATA_LOADED)
        assert len(events) == 1

        hub.unsubscribe(EventType.DATA_LOADED, callback)
        hub.publish(EventType.DATA_LOADED)
        assert len(events) == 1

    def test_filtered_source_is_ignored(self, hub):
        events = []
        hub.subscribe(EventType.NODE_SELECTED, events.append)
        hub.add_source_filter(EventType.NODE_SELECTED, "form")
        hub.publish(EventType.NODE_SELECTED, source="form")
        hub.publish(EventType.NODE_SELECTED, source="tree")
        assert [event.source for event in events] == ["tree"]

    def test_failing_subscriber_does_not_stop_others(self, hub):
        def fail(event):
            raise ValueError("broken")

        events, errors = [], []
        hub.subscribe(EventType.DATA_LOADED, fail)
        hub.subscribe(EventType.DATA_LOADED, events.append)
        hub.subscribe(EventType.APP_ERROR, errors.append)
        hub.publish(EventType.DATA_LOADED)

        assert len(events) == 1
        assert [event.data["error"] for event in errors] == ["broken"]

    def test_running_hub_calls_subscribers_on_its_own_thread(self, hub):
        done = threading.Event()
        names = []

        def callback(event):
            names.append(threading.current_thread().name)
            done.set()

        hub.subscribe(EventType.DATA_LOADED, callback)
        hub.start()
        hub.publish(EventType.DATA_LOADED)
        assert done.wait(5)
        assert names == ["EventHubProcessor"]

    def test_waiting_events_are_handled_by_priority(self, hub):
        hub._running = True  # 処理用のスレッドを動かさずに、待ち行列へ入れる
        for priority in (EventPriority.LOW, EventPriority.HIGHEST, EventPriority.NORMAL):
            hub.publish(EventType.DATA_LOADED, priority=priority)
        hub._running = False

        order = [hub._event_queue.get_nowait().priority for _ in range(3)]
        assert order == [EventPriority.HIGHEST, EventPriority.NORMAL, EventPriority.LOW]


class TestEventAwareManager:
    class Listener(EventAwareManager):
        def __init__(self, hub=None):
            super().__init__({}, {}, None, "listener", hub)
            self.received = []

        def _setup_event_subscriptions(self):
            self.subscribe_to_event(EventType.NODE_SELECTED)

        def _handle_node_selected(self, event):
            self.received.append(event.data)

    def test_event_reaches_the_matching_method(self, hub):
        listener = self.Listener()
        listener.set_event_hub(hub)
        sender = EventAwareManager({}, {}, None, "sender", hub)
        sender.publish_event(EventType.NODE_SELECTED, "a")
        assert listener.received == ["a"]

    def test_changing_or_leaving_the_hub_stops_events(self, hub):
        listener = self.Listener()
        listener.set_event_hub(hub)
        listener.set_event_hub(EventHub())
        hub.publish(EventType.NODE_SELECTED, "old hub")

        listener.set_event_hub(hub)
        listener.cleanup()
        hub.publish(EventType.NODE_SELECTED, "after cleanup")
        assert listener.received == []


class TestErrorEvents:
    @pytest.fixture
    def handler(self, hub):
        handler = ErrorHandler({"event_hub": hub}, {})
        setup_error_event_listeners(handler, hub)
        return handler

    def test_error_from_other_source_is_recorded(self, hub, handler):
        hub.publish(EventType.APP_ERROR, {"error": "broken", "file": "a.json"}, source="loader")
        assert [(error.message, error.context) for error in handler.error_history] == [("broken", {"file": "a.json"})]

    def test_own_error_is_not_recorded_twice(self, handler):
        handler.handle_error(AppError("broken", category=ErrorCategory.FILE_IO))
        assert len(handler.error_history) == 1
