"""
開いて保存したときにJSONの内容が保たれること、編集・追加・削除・移動した箇所だけが
変わること、すべてのデータがツリーに表示されることを確認するテスト。

ツリーやフォームの描画も保存結果に影響するため、モックではなく実際のFletを使い、
アプリと同じマネージャーの組み合わせで動かす。
"""
import importlib
import json
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

EXAMPLES = sorted((Path(__file__).parent.parent / "docs" / "examples").glob("*.json"))

NESTED = {
    "company": {"name": "A", "address": {"city": "Tokyo"}},
    "departments": [
        {"id": "d1", "name": "Dev", "staff": [{"n": "x"}, {"n": "y"}]},
        {"id": "d2", "name": "Ops"},
    ],
}
FLAT = [
    {"id": "a", "name": "a", "children": ["b", "c"]},
    {"id": "b", "name": "b", "children": []},
    {"id": "c", "name": "c", "children": ["d"]},
    {"id": "d", "name": "d", "children": [], "address": {"city": "x", "zip": "1", "area": 1, "floor": 2}},
]


def copy_of(data):
    return json.loads(json.dumps(data))


def walk(controls):
    """画面の部品を、入れ子の中も含めて順に返す"""
    for control in controls:
        yield control
        yield from walk(getattr(control, "controls", None) or [])
        content = getattr(control, "content", None)
        if content is not None and not isinstance(content, str):
            yield from walk([content])


@pytest.fixture(scope="module")
def managers():
    """他のテストが差し替えたFletのモックを外して、マネージャーを読み込む"""
    def is_reloaded(name):
        return name.split(".")[0] in ("flet", "flet_desktop") or name.startswith("src.managers")

    with patch.dict(sys.modules):
        for name in [name for name in sys.modules if is_reloaded(name)]:
            del sys.modules[name]
        flet = importlib.import_module("flet")
        classes = {
            f"{name}_manager": getattr(importlib.import_module(f"src.managers.{name}_manager"), class_name)
            for name, class_name in [
                ("analysis", "AnalysisManager"),
                ("data", "DataManager"),
                ("ui", "UIManager"),
                ("form", "FormManager"),
                ("search", "SearchManager"),
                ("drag_drop", "DragDropManager"),
            ]
        }
        # 画面に表示していない部品のupdate()は例外になるため、何もしないようにする
        with patch.object(flet.Control, "update", lambda self: None):
            yield classes


class Editor:
    """画面操作に相当する処理をまとめて呼び出す"""

    def __init__(self, managers, folder):
        self.folder = folder
        self.state = {
            "raw_data": None, "data_map": {}, "children_map": {}, "root_ids": [], "selected_node_id": None,
            "edit_buffer": {}, "is_dirty": False, "tree_drag_locked": False, "file_path": None,
        }
        self.controls = {"tree_view": MagicMock(controls=[]), "detail_form_column": MagicMock(controls=[])}
        for name, manager_class in managers.items():
            self.state[name] = manager_class(self.state, self.controls, MagicMock())

    def open(self, data):
        path = self.folder / "in.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.state["data_manager"].load_json_file(str(path))
        return self

    def edit(self, node_id, **values):
        self.state["selected_node_id"] = node_id
        self.state["edit_buffer"] = values
        self.state["is_dirty"] = True
        self.state["form_manager"].save_changes(MagicMock())

    def tree(self):
        """ツリーに表示される行を（階層, ラベル）の一覧で返す"""
        self.state["ui_manager"].update_tree_view()
        rows = [
            control.content.controls for control in walk(self.controls["tree_view"].controls)
            if str(getattr(control, "key", None)).startswith("tree_node_")
        ]
        return [(row[0].width // 20, row[2].value) for row in rows]

    def inputs(self, node_id):
        """ノードを選択して、フォームに表示される入力欄をキーパスごとに返す"""
        self.state["selected_node_id"] = node_id
        self.state["form_manager"].update_detail_form(node_id)
        return {
            control.data["path"]: control for control in walk(self.controls["detail_form_column"].controls)
            if hasattr(control, "on_change") and isinstance(control.data, dict)
        }

    def type(self, node_id, key_path, value):
        """フォームの入力欄に値を入れて確定する"""
        control = self.inputs(node_id)[key_path]
        control.value = value
        control.on_change(MagicMock(control=control))
        self.state["form_manager"].save_changes(MagicMock())
        return control

    def add(self, **values):
        self.state["edit_buffer"] = values
        self.state["form_manager"].commit_new_node(MagicMock())

    def delete(self, node_id):
        self.state["data_manager"].delete_node(node_id)
        self.state["ui_manager"].update_tree_view()

    def drop(self, node_id, before=None, into=None):
        event = MagicMock()
        event.page.get_control.return_value.data = node_id
        event.control.data = (
            {"target_type": "parent", "parent_id": into} if into else {"target_type": "sibling", "before_id": before}
        )
        self.state["drag_drop_manager"].on_node_drop(event)

    def saved(self):
        path = self.folder / "out.json"
        assert self.state["data_manager"].save_json_file(str(path)) is True
        return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def editor(managers, tmp_path):
    return Editor(managers, tmp_path)


class TestUnedited:
    """何も編集せずに保存する"""

    @pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.name)
    def test_example_files(self, editor, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert editor.open(data).saved() == data

    @pytest.mark.parametrize("data", [
        pytest.param(NESTED, id="nested_object"),
        pytest.param(FLAT, id="linked_records"),
        pytest.param({"name": "app", "version": "1.0", "scripts": {"build": "x"}}, id="config_object"),
        pytest.param([{"id": 2, "children": []}, {"id": 1, "children": [2]}], id="child_before_parent"),
        pytest.param([{"id": 1, "name": "a"}, {"id": 1, "name": "b"}, {"id": 2, "name": "c"}], id="duplicate_id"),
        pytest.param([{"id": 1, "name": "a"}, {"name": "b"}, {"id": 2, "name": "c"}], id="missing_id"),
        pytest.param(
            [{"id": "a", "children": ["c"]}, {"id": "b", "children": ["c"]}, {"id": "c", "children": []}],
            id="shared_child",
        ),
        pytest.param([{"id": "a", "children": [{"id": "b", "children": []}]}], id="embedded_children"),
        pytest.param([[{"a": 1}], [{"a": 2}]], id="list_of_lists"),
        pytest.param({"items": [], "groups": [{"items": [{"k": 1}]}, {"items": []}]}, id="empty_lists"),
    ])
    def test_structure_is_kept(self, editor, data):
        assert editor.open(data).saved() == data


class TestNestedJson:
    """IDで参照し合わない、入れ子のJSONを操作する"""

    def test_edit(self, editor):
        editor.open(NESTED)
        editor.edit("root.company", name="B")
        editor.edit("d1", name="Dev2")
        editor.edit("root", **{"company.address.city": "Osaka"})

        expected = copy_of(NESTED)
        expected["company"] = {"name": "B", "address": {"city": "Osaka"}}
        expected["departments"][0]["name"] = "Dev2"
        assert editor.saved() == expected

    def test_edit_after_id_change(self, editor):
        editor.open(NESTED)
        editor.edit("d1", id="d9")
        assert editor.state["selected_node_id"] == "d9"
        editor.edit("d9", name="after")

        expected = copy_of(NESTED)
        expected["departments"][0].update(id="d9", name="after")
        assert editor.saved() == expected

    def test_edit_child_after_its_list_was_replaced(self, editor):
        editor.open(NESTED)
        editor.edit("root", departments=[{"id": "d1", "name": "copy"}])
        editor.edit("d1", name="after")

        assert editor.saved()["departments"] == [{"id": "d1", "name": "after"}]

    def test_delete_then_edit_following_item(self, editor):
        editor.open(NESTED)
        editor.delete("root.departments[0].staff[0]")
        editor.edit("root.departments[0].staff[0]", n="z")

        expected = copy_of(NESTED)
        expected["departments"][0]["staff"] = [{"n": "z"}]
        assert editor.saved() == expected

    def test_add_makes_a_list_of_records(self, editor):
        editor.open(NESTED)
        editor.add(id="n1", name="new")
        assert editor.saved() == [NESTED, {"id": "n1", "name": "new"}]

    def test_move_before_sibling(self, editor):
        editor.open(NESTED)
        editor.drop("d2", before="d1")

        expected = copy_of(NESTED)
        expected["departments"].reverse()
        assert editor.saved() == expected

    def test_move_into_other_parent(self, editor):
        editor.open(NESTED)
        editor.drop("root.departments[0].staff[0]", into="d2")

        departments = editor.saved()["departments"]
        assert departments[0]["staff"] == [{"n": "y"}]
        assert departments[1]["staff"] == [{"n": "x"}]

    @pytest.mark.parametrize("node_id, target", [
        pytest.param("root.company", {"before": "d1"}, id="object_value_into_list"),
        pytest.param("d1", {"before": "root.departments[0].staff[0]"}, id="into_own_descendant"),
    ])
    def test_impossible_move_changes_nothing(self, editor, node_id, target):
        editor.open(NESTED)
        editor.drop(node_id, **target)
        assert editor.saved() == NESTED


class TestLinkedRecords:
    """IDで親子を参照し合うレコードの配列を操作する"""

    def test_edit(self, editor):
        editor.open(FLAT)
        editor.edit("b", name="B")

        expected = copy_of(FLAT)
        expected[1]["name"] = "B"
        assert editor.saved() == expected

    def test_edit_with_duplicate_id_changes_one_record(self, editor):
        editor.open([{"id": 1, "name": "a"}, {"id": 1, "name": "b"}, {"id": 2, "name": "c"}])
        shown = editor.state["data_map"]["1"]["name"]
        editor.edit("1", name="edited")

        names = [record["name"] for record in editor.saved()]
        assert names == ["edited" if name == shown else name for name in ["a", "b", "c"]]

    def test_edit_record_containing_item_with_same_id(self, editor):
        editor.open([{"id": 1, "name": "Dev", "members": [{"id": 1, "name": "x"}, {"id": 2, "name": "y"}]}])
        editor.edit("1", name="edited")
        assert editor.saved() == [
            {"id": 1, "name": "edited", "members": [{"id": 1, "name": "x"}, {"id": 2, "name": "y"}]}
        ]

    def test_edit_inner_object_after_it_was_replaced(self, editor):
        editor.open(FLAT)
        editor.edit("d", address={"city": "n", "zip": "2", "area": 1, "floor": 2})
        editor.edit("d.address", city="z")

        expected = copy_of(FLAT)
        expected[3]["address"] = {"city": "z", "zip": "2", "area": 1, "floor": 2}
        assert editor.saved() == expected

    def test_id_change_updates_parent_link(self, editor):
        editor.open(FLAT)
        editor.edit("b", id="z")

        expected = copy_of(FLAT)
        expected[0]["children"] = ["z", "c"]
        expected[1]["id"] = "z"
        assert editor.saved() == expected

    def test_add(self, editor):
        editor.open(FLAT)
        editor.add(id="e", name="e")
        assert editor.saved() == FLAT + [{"id": "e", "name": "e"}]

    def test_delete_removes_descendants_and_link(self, editor):
        editor.open(FLAT)
        editor.delete("c")
        assert editor.saved() == [{"id": "a", "name": "a", "children": ["b"]}, FLAT[1]]

    def test_delete_all(self, editor):
        editor.open([{"id": 1, "name": "a"}])
        editor.delete("1")
        assert editor.saved() == []

    def test_move_keeps_all_records(self, editor):
        data = FLAT + [{"name": "no id"}]
        editor.open(data)
        editor.drop("b", into="c")

        a, b, c, d = copy_of(FLAT)
        a["children"], c["children"] = ["c"], ["d", "b"]
        assert editor.saved() == [a, c, d, {"name": "no id"}, b]

    def test_move_renumbers_ids(self, editor):
        editor.open([{"id": 1, "name": "a"}, {"id": 2, "name": "b"}, {"id": 3, "name": "c"}])
        editor.drop("3", before="1")
        assert editor.saved() == [{"id": 1, "name": "c"}, {"id": 2, "name": "a"}, {"id": 3, "name": "b"}]

    def test_move_keeps_ids_when_renumbering_would_collide(self, editor):
        """子を1から振り直すと親のID 1と重なる場合"""
        editor.open([{"id": 1, "children": [2, 3]}, {"id": 2, "children": []}, {"id": 3, "children": []}])
        editor.drop("3", before="2")
        assert editor.saved() == [{"id": 1, "children": [3, 2]}, {"id": 3, "children": []}, {"id": 2, "children": []}]

    @pytest.mark.parametrize("node_id, target", [
        pytest.param("a", {"before": "d"}, id="into_own_descendant"),
        pytest.param("b", {"into": "d.address"}, id="into_inner_object"),
        pytest.param("b", {"before": "d.address"}, id="before_inner_object"),
    ])
    def test_impossible_move_changes_nothing(self, editor, node_id, target):
        editor.open(FLAT)
        editor.drop(node_id, **target)
        assert editor.saved() == FLAT


class TestForm:
    """フォームの入力欄から値を編集する"""

    @pytest.mark.parametrize("value, key_path, text, expected", [
        pytest.param({"2023": 10, "2024": 20}, "v.2023", "11", {"2023": 11, "2024": 20}, id="numeric_key"),
        pytest.param({"d.e": 1, "d": {"e": 2}}, "v.d.e", "3", {"d.e": 3, "d": {"e": 2}}, id="key_with_dot"),
        pytest.param({"k[0]": "a"}, "v.k[0]", "b", {"k[0]": "b"}, id="key_with_bracket"),
        pytest.param([{"a": [1, 2]}], "v[0].a[1]", "5", [{"a": [1, 5]}], id="list_item"),
        pytest.param([[1, 2]], "v[0]", "[1, 3]", [[1, 3]], id="list_in_list"),
        pytest.param([None, "x"], "v[0]", "01", ["01", "x"], id="null_list_item"),
        pytest.param([True, "x"], "v[0]", False, [False, "x"], id="bool_list_item"),
        pytest.param({}, "v", '{"a": 1}', {"a": 1}, id="empty_object"),
        pytest.param({}, "v", '{"a": ', {}, id="incomplete_json"),
        pytest.param(100, "v", "99.5", 99.5, id="decimal_in_integer"),
        pytest.param(1, "v", "12345678901234567891", 12345678901234567891, id="long_integer"),
        pytest.param(None, "v", "0901234567", "0901234567", id="leading_zero"),
    ])
    def test_only_typed_value_changes(self, editor, value, key_path, text, expected):
        editor.open([{"id": 1, "v": value}, {"id": 2, "v": value}])
        editor.type("1", key_path, text)
        assert editor.saved() == [{"id": 1, "v": expected}, {"id": 2, "v": value}]

    @pytest.mark.parametrize("value, shown", [
        pytest.param(None, "", id="null"),
        pytest.param("text", "text", id="string"),
        pytest.param(3, "3", id="number"),
        pytest.param(True, True, id="bool"),
    ])
    def test_value_of_minority_type(self, editor, value, shown):
        """他のレコードの多くが辞書の項目でも、実際の値の型で表示する"""
        editor.open([{"id": 1, "v": {"a": 1}}, {"id": 2, "v": {"a": 2}}, {"id": 3, "v": value}])
        assert editor.inputs("3")["v"].value == shown

    def test_incomplete_json_shows_error(self, editor):
        editor.open([{"id": 1, "v": {}}])
        control = editor.inputs("1")["v"]
        for text, has_error in [('{"a"', True), ('{"a": 1}', False), ("12", True)]:
            control.value = text
            control.on_change(MagicMock(control=control))
            assert bool(control.error_text) is has_error

    def test_inputs_have_no_key(self, editor):
        """入力欄やその親にkeyがあると、1文字入力するたびにフォーカスが外れる"""
        editor.open(FLAT)
        editor.state["highlight_field_paths"] = ["address.city"]
        editor.inputs("d")

        keyed = [control for control in walk(editor.controls["detail_form_column"].controls) if getattr(control, "key", None)]
        assert [control.key for control in keyed] == ["field_address.city"]
        assert keyed[0].content is None

    def test_new_record_form(self, editor):
        """追加フォームは見本のレコードと同じ項目を空にして表示し、子は引き継がない"""
        editor.open([{"id": "n1", "ok": True, "count": 3, "children": ["n2"]}, {"id": "n2", "ok": False, "count": 1, "children": []}])
        editor.state["form_manager"].update_add_form()
        assert editor.state["edit_buffer"] == {"id": "n3", "ok": False, "count": 0, "children": []}

    def test_new_record_without_id(self, editor):
        editor.open([{"name": "x", "price": 1}, {"name": "x", "price": 1}])
        editor.state["form_manager"].update_add_form()
        editor.state["form_manager"].commit_new_node(MagicMock())
        assert editor.saved()[2] == {"name": "", "price": 0}

    def test_delete_list_item_in_new_record(self, editor):
        editor.open(FLAT)
        editor.state["edit_buffer"] = {"id": "e", "rows[0].n": 1, "rows[1].n": 2, "rows[2].n": 3}
        editor.state["form_manager"].delete_list_item_in_add_mode(MagicMock(), "rows", 0)
        assert editor.state["edit_buffer"] == {"id": "e", "rows[0].n": 2, "rows[1].n": 3}


class TestInference:
    """IDや子の項目を推定して、ツリーに表示する"""

    @pytest.mark.parametrize("data, expected", [
        pytest.param(
            [{"id": 1, "name": "a", "scores": [2, 1]}, {"id": 2, "name": "b", "scores": [1]}],
            [(0, "1: a"), (0, "2: b")], id="number_list_is_not_children",
        ),
        pytest.param(
            [{"name": "a", "price": 1}, {"name": "b", "price": 2}, {"name": "a", "price": 3}],
            [(0, "name: a"), (0, "name: b"), (0, "name: a")], id="price_is_not_id",
        ),
        pytest.param(
            [{"name": "a", "paid": "yes"}, {"name": "a", "paid": "no"}],
            [(0, "name: a"), (0, "name: a")], id="paid_is_not_id",
        ),
        pytest.param(
            [{"id": 1, "name": "a"}, {"id": 1, "name": "b"}, {"name": "c"}],
            [(0, "1: a"), (0, "1: b"), (0, "name: c")], id="duplicate_or_missing_id",
        ),
        pytest.param(
            [{"id": "a", "name": "A", "next": [{"id": "b", "name": "B", "next": [{"id": "c", "name": "C"}]}]}],
            [(0, "a: A"), (1, "b: B"), (2, "c: C")], id="embedded_children",
        ),
        pytest.param(
            [{"id": "a", "description": "A", "text": "T", "next": [{"id": "b", "description": "", "text": "B"}]}],
            [(0, "a: A"), (1, "b: B")], id="empty_label",
        ),
        pytest.param(
            [{"id": 1, "name": "a", "children": [2]}, {"id": 2, "name": "b", "children": [1]}],
            [(0, "1: a"), (1, "2: b")], id="circular_reference",
        ),
        pytest.param(
            [{"id": 1, "name": "a", "depth": 0}, {"id": 2, "name": "b", "depth": 1}],
            [(0, "1: a"), (0, "2: b")], id="depth_without_children",
        ),
        pytest.param(
            [{"id": 1, "name": "a", "depth": 0, "children": [2]}, {"id": 2, "name": "b", "depth": 0, "children": []}],
            [(0, "1: a"), (1, "2: b")], id="child_with_same_depth",
        ),
        pytest.param(
            [{"id": "1.1", "name": "a", "children": ["1.1.1"]}, {"id": "1.1.1", "name": "b", "children": []}],
            [(0, "1.1: a"), (1, "1.1.1: b")], id="id_with_dot",
        ),
        pytest.param(
            [{"id": "a", "name": "A", "b": {"p": 1, "q": 2, "r": 3, "s": 4}}, {"id": "a.b", "name": "B"}],
            [(0, "a: A"), (1, "p: 1"), (0, "a.b: B")], id="inner_object_named_like_other_id",
        ),
    ])
    def test_every_record_is_shown(self, editor, data, expected):
        assert editor.open(data).tree() == expected

    def test_deleting_keeps_values_of_plain_lists(self, editor):
        """数値のリストを子の参照とみなして、値を消さないこと"""
        editor.open([{"id": 1, "name": "a", "scores": [2, 2]}, {"id": 2, "name": "b", "scores": [5]}])
        editor.delete("2")
        assert editor.saved() == [{"id": 1, "name": "a", "scores": [2, 2]}]


def test_search_runs_only_for_last_input(editor):
    """Fletは1文字ごとのイベントを別々のスレッドで同時に処理する"""
    editor.open(FLAT)
    search = editor.state["search_manager"]
    field = MagicMock()
    terms = []
    with patch.object(search, "perform_search", lambda: terms.append(search.search_term)):
        threads = []
        for text in ["t", "to", "tok"]:
            field.value = text
            threads.append(threading.Thread(target=search.on_search_change, args=[MagicMock(control=field)]))
            threads[-1].start()
        for thread in threads:
            thread.join()
    assert terms == ["tok"]


def test_failed_save_keeps_existing_file(editor):
    path = editor.folder / "out.json"
    path.write_text("[1]", encoding="utf-8")
    editor.open(FLAT)
    editor.state["raw_data"].append({"id": "x", "value": object()})

    assert editor.state["data_manager"].save_json_file(str(path)) is False
    assert path.read_text(encoding="utf-8") == "[1]"
