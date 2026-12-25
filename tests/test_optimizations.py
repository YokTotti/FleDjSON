"""大きなファイルの読み込みと、ツリーの表示範囲を扱う部品のテスト。"""
import json
import threading

import pytest

from optimizations import BackgroundProcessor, CachedDataManager, LazyJSONLoader, TreeOptimizer


class TestLazyJSONLoader:
    @pytest.mark.parametrize("data, kind", [([{"id": 1}, {"id": 2}], "array"), ({"a": 1}, "object")])
    def test_structure_and_content(self, tmp_path, data, kind):
        path = tmp_path / "data.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        loader = LazyJSONLoader(str(path))

        structure = loader.get_structure()
        assert (structure["type"], structure["file_size"]) == (kind, path.stat().st_size)
        assert loader.load_full() == data

    def test_file_is_read_once(self, tmp_path):
        path = tmp_path / "data.json"
        path.write_text("[1]", encoding="utf-8")
        loader = LazyJSONLoader(str(path))
        loader.load_full()
        path.unlink()
        assert loader.load_full() == [1]

    def test_unreadable_file(self, tmp_path):
        loader = LazyJSONLoader(str(tmp_path / "missing.json"))
        assert "error" in loader.get_structure()
        with pytest.raises(IOError):
            loader.load_full()


class TestCachedDataManager:
    def test_value_is_loaded_once_until_invalidated(self):
        cache = CachedDataManager()
        values = iter(["first", "second", "third"])
        load = lambda: next(values)

        assert [cache.get("key", load), cache.get("key", load)] == ["first", "first"]
        cache.invalidate("key")
        assert cache.get("key", load) == "second"
        cache.clear()
        assert cache.get("key", load) == "third"

    def test_least_used_value_is_dropped(self):
        cache = CachedDataManager(cache_size=2)
        cache.get("often", lambda: 1)
        cache.get("often", lambda: 1)
        cache.get("rare", lambda: 2)
        cache.get("new", lambda: 3)

        assert cache.get("often", lambda: "reloaded") == 1
        assert cache.get("rare", lambda: "reloaded") == "reloaded"


class TestBackgroundProcessor:
    @pytest.fixture
    def processor(self):
        processor = BackgroundProcessor()
        yield processor
        processor.stop()

    def run(self, processor, func, *args):
        """処理が終わるまで待ち、結果と例外のどちらで知らされたかを返す"""
        done = threading.Event()
        outcome = []

        def notify(kind):
            return lambda value: (outcome.append((kind, value)), done.set())

        processor.submit(func, notify("result"), notify("error"), *args)
        assert done.wait(5)
        return outcome

    def test_result(self, processor):
        threads = []

        def add(a, b):
            threads.append(threading.current_thread())
            return a + b

        assert self.run(processor, add, 1, 2) == [("result", 3)]
        assert threads != [threading.current_thread()]

    def test_error_does_not_stop_later_tasks(self, processor):
        (kind, error), = self.run(processor, int, "x")
        assert kind == "error" and isinstance(error, ValueError)
        assert self.run(processor, int, "5") == [("result", 5)]


class TestTreeOptimizer:
    """aの下にb、bの下にcがあり、dは独立しているツリー"""

    @pytest.fixture
    def tree(self):
        tree = TreeOptimizer({}, {"children_map": {"a": ["b"], "b": ["c"]}})
        tree.initialize(["a", "d"], dict.fromkeys("abcd"))
        return tree

    def visible(self, tree):
        return {node_id for node_id in "abcd" if tree.is_node_visible(node_id)}

    def test_only_roots_are_expanded_at_first(self, tree):
        assert tree.node_depths == {"a": 0, "b": 1, "c": 2, "d": 0}
        assert self.visible(tree) == {"a", "b", "d"}

    def test_expand_and_collapse(self, tree):
        assert tree.expand_node("b") is True
        assert tree.expand_node("b") is False
        assert self.visible(tree) == {"a", "b", "c", "d"}

        assert tree.collapse_node("a") is True
        assert tree.collapse_node("a") is False
        assert self.visible(tree) == {"a", "d"}

    def test_viewport_is_limited_to_the_tree(self, tree):
        tree.set_viewport(-1, 2)
        assert tree.get_viewport_nodes() == ["a", "d"]
        tree.set_viewport(2, 100)
        assert tree.get_viewport_nodes() == ["b"]
