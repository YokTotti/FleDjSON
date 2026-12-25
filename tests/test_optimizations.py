"""キャッシュと、ツリーの表示範囲を扱う部品のテスト。"""
import pytest

from optimizations import CachedDataManager, TreeOptimizer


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
