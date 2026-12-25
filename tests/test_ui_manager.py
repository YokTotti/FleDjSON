"""ツリーとフォームの表示を担当するUIManagerのテスト。"""
from unittest.mock import MagicMock

import flet as ft
import pytest

from managers.ui_manager import UIManager

DATA = {
    "1": {"id": "1", "name": "Parent"},
    "2": {"id": "2", "name": "Child 1"},
    "3": {"id": "3", "name": "Child 2"},
}


@pytest.fixture
def ui(without_page):
    app_state = {
        "raw_data": list(DATA.values()), "data_map": DATA, "children_map": {"1": ["2", "3"]}, "root_ids": ["1"],
        "id_key": "id", "label_key": "name", "selected_node_id": None, "tree_drag_locked": True,
        "analysis_results": {
            "heuristic_suggestions": {"identifier": "id", "children_link": "children", "label": "name"},
            "field_details": [],
        },
    }
    controls = {
        "tree_view": ft.Column(), "detail_form_column": ft.Column(), "detail_save_button": ft.Button(),
        "detail_cancel_button": ft.TextButton(), "detail_delete_button": ft.Button(),
    }
    return UIManager(app_state, controls, MagicMock())


@pytest.mark.parametrize("label_key, record, expected", [
    pytest.param("name", {"id": "1", "name": "Test", "value": 100}, "1: Test", id="label"),
    pytest.param("title", {"id": "1", "name": "Test"}, "name: Test", id="label_is_missing"),
    pytest.param("name", {"id": "1", "_private": "hidden"}, "Object (1)", id="nothing_to_show"),
])
def test_display_label(ui, label_key, record, expected):
    ui.app_state["label_key"] = label_key
    assert ui.get_node_display_label("1", record) == expected


def is_row(control):
    return isinstance(control, ft.Container) and isinstance(control.content, ft.Row)


def tree_rows(tiles):
    """（階層, ラベル, 部品の種類）を上から順に返す"""
    rows = []
    for tile in tiles:
        item = tile
        while not is_row(item) and getattr(item, "content", None):
            item = item.content
        if is_row(item):
            indent, _, label = item.content.controls
            rows.append((indent.width // 20, label.value, type(tile)))
    return rows


@pytest.mark.parametrize("locked, kind", [(True, ft.Container), (False, ft.Draggable)])
def test_tree_rows(ui, locked, kind):
    """移動ロックを外したときだけ、行をドラッグできる"""
    ui.app_state["tree_drag_locked"] = locked
    rows = tree_rows(ui.build_list_tiles(["1"], depth=0))
    assert rows == [(0, "1: Parent", kind), (1, "2: Child 1", kind), (1, "3: Child 2", kind)]


def test_selected_row_is_highlighted(ui):
    tiles = ui.build_list_tiles(["1"], depth=0)

    def highlighted():
        return [tile.data for tile in tiles if is_row(tile) and tile.bgcolor]

    assert highlighted() == []
    ui.update_node_style_recursive(tiles, "2", True)
    assert highlighted() == ["2"]
    ui.update_node_style_recursive(tiles, "2", False)
    assert highlighted() == []


def test_clear_detail_form(ui):
    column = ui.ui_controls["detail_form_column"]
    column.controls = [ft.Text("1"), ft.Text("2")]
    ui.clear_detail_form()

    assert [control.value for control in column.controls] == ["ノードを選択してください"]
    assert not any(ui.ui_controls[f"detail_{name}_button"].visible for name in ("save", "cancel", "delete"))
