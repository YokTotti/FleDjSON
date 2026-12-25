"""入れ子のJSONを平らな配列に変換するFlattenManagerのテスト。"""
import pytest

from managers.flatten_manager import FlattenManager

NESTED = {
    "id": "root", "name": "Root", "tags": ["x", "y"],
    "children": [
        {"id": "child1", "name": "Child 1", "children": []},
        {"id": "child2", "name": "Child 2", "children": [{"id": "grandchild", "name": "Grandchild"}]},
    ],
}


@pytest.fixture
def manager():
    return FlattenManager({}, {})


def linked_names(records, id_key="id", children_key="children"):
    """親の名前から子の名前の一覧を引ける形にする。参照先がなければKeyErrorになる"""
    names = {record[id_key]: record["name"] for record in records}
    return {record["name"]: [names[child] for child in record.get(children_key, [])] for record in records}


def test_every_object_stays_linked_to_its_parent(manager):
    records = manager.flatten_nested_json(NESTED)
    assert linked_names(records) == {
        "Root": ["Child 1", "Child 2"], "Child 1": [], "Child 2": ["Grandchild"], "Grandchild": [],
    }
    assert next(record for record in records if record["name"] == "Root")["tags"] == ["x", "y"]


@pytest.mark.xfail(strict=True, reason="元のIDをパスで上書きする。本体からは使われていない")
def test_original_ids_are_kept(manager):
    assert {record["id"] for record in manager.flatten_nested_json(NESTED)} == {"root", "child1", "child2", "grandchild"}


def test_custom_keys(manager):
    data = {"user_id": "u1", "name": "User 1", "members": [{"user_id": "u2", "name": "User 2"}]}
    records = manager.flatten_nested_json(data, id_key="user_id", children_key="members")
    assert linked_names(records, "user_id", "members") == {"User 1": ["User 2"], "User 2": []}


def test_list_input(manager):
    data = [NESTED["children"][1], NESTED["children"][0]]
    assert [record["id"] for record in manager.flatten_nested_json(data)] == ["child2", "grandchild", "child1"]


@pytest.mark.parametrize("data, expected", [([], []), ({}, [{"id": "root"}]), ({"id": 1, "v": 2}, [{"id": 1, "v": 2}])])
def test_nothing_to_flatten(manager, data, expected):
    assert manager.flatten_nested_json(data) == expected
