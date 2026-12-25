"""
drag_drop_manager.py
ドラッグ＆ドロップ操作を管理するマネージャークラス

FleDjSONでのドラッグ＆ドロップ機能を提供する
ノードの移動、階層構造の編集、ツリービューの操作などの機能を担当する
"""

import flet as ft
from flet import Colors
from typing import Dict, List, Any, Optional, Callable, Tuple, Set, Union
from translation import t
from notification_system import NotificationSystem


class DragDropManager:
    """
    ドラッグ＆ドロップ機能を管理するクラス
    
    ノードのドラッグ＆ドロップ操作、ツリー構造の編集、深度の更新などを担当する
    UI要素のドラッグ状態やドロップ先の視覚的フィードバックも提供する
    
    Attributes:
        app_state (Dict): アプリケーションの状態を保持する辞書
        ui_controls (Dict): UIコントロールを保持する辞書
        page (ft.Page): Fletページオブジェクト
        ui_state_manager: UIStateManagerのインスタンス
        data_manager: DataManagerのインスタンス
        ui_manager: UIManagerのインスタンス
    """
    
    def __init__(self, app_state: Dict[str, Any], ui_controls: Dict[str, Any], page: Optional[ft.Page] = None):
        """
        初期化
        
        Args:
            app_state: アプリケーションの状態辞書
            ui_controls: UIコントロールの辞書
            page: Fletページ
        """
        self.app_state = app_state
        self.ui_controls = ui_controls
        self.page = page or app_state.get("page")
        
        # 他のマネージャーへの参照（初期化後に設定される）
        self.ui_state_manager = None
        self.data_manager = None
        self.ui_manager = None
        
        # app_stateから既存のマネージャーがあれば取得
        self._load_managers_from_app_state()
        
        # DragDropManagerをapp_stateに登録
        self.app_state["drag_drop_manager"] = self
        
        # 環境変数に基づく初期化メッセージ
        from debug_control import print_init
        print_init("[OK] DragDropManager initialized.")
    
    def _load_managers_from_app_state(self):
        """app_stateから他のマネージャーへの参照を取得"""
        if "ui_state_manager" in self.app_state:
            self.ui_state_manager = self.app_state["ui_state_manager"]
        
        if "data_manager" in self.app_state:
            self.data_manager = self.app_state["data_manager"]
        
        if "ui_manager" in self.app_state:
            self.ui_manager = self.app_state["ui_manager"]
    
    def set_ui_state_manager(self, ui_state_manager):
        """UIStateManagerを設定"""
        self.ui_state_manager = ui_state_manager
        return self
    
    def set_data_manager(self, data_manager):
        """DataManagerを設定"""
        self.data_manager = data_manager
        return self
    
    def set_ui_manager(self, ui_manager):
        """UIManagerを設定"""
        self.ui_manager = ui_manager
        return self
    
    def on_drag_hover(self, e: ft.ControlEvent, is_hovering: bool, is_node: bool = False):
        """
        DragTargetのホバー状態に応じて見た目を変更する
        
        Args:
            e: ControlEventオブジェクト
            is_hovering: ホバー中かどうか
            is_node: ノード自体へのドラッグかどうか
        """
        target_control = e.control.content if isinstance(e.control, ft.DragTarget) else e.control
        target_data = e.control.data if hasattr(e.control, 'data') else {}
        target_id = target_data.get("parent_id") if is_node else target_data.get("before_id")

        try:
            if is_node:
                if hasattr(target_control, 'bgcolor'):
                    original_bgcolor = Colors.with_opacity(0.05, Colors.PRIMARY) if self.app_state.get("selected_node_id") == target_id else None
                    target_control.bgcolor = Colors.PRIMARY_CONTAINER if is_hovering else original_bgcolor
            else:
                if hasattr(target_control, 'bgcolor'):
                    target_control.bgcolor = Colors.PRIMARY if is_hovering else None
                    target_control.height = 10 if is_hovering else 5

            if hasattr(target_control, '_page') and target_control._page is not None:
                target_control.update()
            elif e.page is not None:
                e.page.update()
        except Exception as ex:
            print(f"[WARNING] Warning: Error in on_drag_hover: {ex}")
    
    def find_node_parent_and_index(self, target_node_id: str) -> Tuple[Optional[str], Optional[int]]:
        """
        指定されたノードIDの親IDとその子リスト内でのインデックスを返す
        
        Args:
            target_node_id: 対象ノードのID
            
        Returns:
            Tuple[親ノードID, インデックス]。親がない場合は(None, index)を返す
        """
        for parent_id, children_ids in self.app_state["children_map"].items():
            if target_node_id in children_ids:
                try:
                    index = children_ids.index(target_node_id)
                    return parent_id, index
                except ValueError:
                    continue
        if target_node_id in self.app_state["root_ids"]:
            try:
                index = self.app_state["root_ids"].index(target_node_id)
                return None, index
            except ValueError:
                pass
        return None, None
    
    def get_node_depth(self, node_id: str, current_depth: int = 0, visited: Optional[set] = None) -> Optional[int]:
        """
        指定されたノードIDの深さを返す (再帰的に探索)
        
        Args:
            node_id: 対象ノードのID
            current_depth: 現在の深さ（再帰呼び出し用）
            visited: 処理済みノードのセット（循環参照防止用）
            
        Returns:
            ノードの深さ（階層レベル）
        """
        if visited is None:
            visited = set()
        if node_id in visited:
            return None
        visited.add(node_id)

        depth_key = self.app_state.get("depth_key")
        if depth_key:
            node_data = self.app_state["data_map"].get(node_id)
            if node_data and depth_key in node_data:
                try:
                    return int(node_data[depth_key])
                except (ValueError, TypeError):
                    pass

        parent_id, _ = self.find_node_parent_and_index(node_id)
        if parent_id is None:
            return 0
        else:
            parent_depth = self.get_node_depth(parent_id, current_depth + 1, visited)
            return parent_depth + 1 if parent_depth is not None else None
    
    def update_node_depth_recursive(self, node_id: str, new_depth: int):
        """
        指定されたノードとその子孫の深さを再帰的に更新する
        
        Args:
            node_id: 更新するノードのID
            new_depth: 設定する新しい深さ
        """
        depth_key = self.app_state.get("depth_key")
        if not depth_key: 
            return

        node_data = self.app_state["data_map"].get(node_id)
        if node_data and isinstance(node_data, dict):
            node_data[depth_key] = new_depth
            
            # raw_dataの対応するノードも更新
            id_key = self.app_state.get("id_key")
            if id_key:
                raw_obj = next((item for item in self.app_state["raw_data"] 
                              if isinstance(item, dict) and str(item.get(id_key)) == node_id), None)
                if raw_obj:
                    raw_obj[depth_key] = new_depth

        # 子ノードも再帰的に更新
        children_ids = self.app_state["children_map"].get(node_id, [])
        for child_id in children_ids:
            self.update_node_depth_recursive(child_id, new_depth + 1)
    
    def is_ancestor(self, potential_ancestor_id: str, node_id: str, visited: Optional[set] = None) -> bool:
        """
        potential_ancestor_id が node_id の祖先であるかチェックする
        
        Args:
            potential_ancestor_id: 祖先候補のノードID
            node_id: 子孫候補のノードID
            visited: 処理済みノードのセット（循環参照防止用）
            
        Returns:
            祖先関係が存在する場合はTrue
        """
        if visited is None:
            visited = set()
        if node_id in visited:
            return False
        visited.add(node_id)

        parent_id, _ = self.find_node_parent_and_index(node_id)
        if parent_id is None:
            return False
        if parent_id == potential_ancestor_id:
            return True
        return self.is_ancestor(potential_ancestor_id, parent_id, visited)
    
    def get_ordered_node_ids(self, node_ids: List[str]) -> List[str]:
        """
        指定されたノードIDリストから深さ優先順のIDリストを生成する
        
        Args:
            node_ids: 順序付けするノードIDのリスト
            
        Returns:
            深さ優先順に並べられたノードIDのリスト
        """
        ordered_ids = []
        for node_id in node_ids:
            ordered_ids.append(node_id)
            children_ids = self.app_state["children_map"].get(node_id, [])
            if children_ids:
                ordered_ids.extend(self.get_ordered_node_ids(children_ids))
        return ordered_ids
    
    def reorder_raw_data(self):
        """app_stateのツリー構造に基づいてraw_dataを並び替える"""
        print("[UPDATE] Reordering raw_data based on tree structure...")
        
        if self.data_manager:
            self.data_manager.reorder_raw_data()
        else:
            print("[ERROR] Cannot reorder raw_data: DataManager not available.")
    
    def on_node_drop(self, e: ft.ControlEvent):
        """
        ノードがドロップされたときの処理
        
        Args:
            e: ドロップイベントのControlEvent
        """
        dragged_node_id = e.page.get_control(e.src_id).data
        target_info = e.control.data

        print(f"[MOVE] Node dropped: {dragged_node_id} -> {target_info}")
        target_type = target_info.get("target_type")
        target_id = target_info.get("before_id") if target_type == "sibling" else target_info.get("parent_id")

        # 自分自身へのドロップを防止
        if dragged_node_id == target_id:
            print("[ERROR] Cannot drop node onto itself.")
            NotificationSystem(e.page).show_error(t("error.cannot_drop_self"))
            return

        # 子孫へのドロップを防止（循環参照になるため）
        if target_id is not None and self.is_ancestor(dragged_node_id, target_id):
            print(f"[ERROR] Cannot drop node {dragged_node_id} onto its descendant {target_id}.")
            NotificationSystem(e.page).show_error(t("error.cannot_drop_descendant"))
            return

        if self.find_node_parent_and_index(dragged_node_id)[1] is None:
            print(f"[ERROR] Could not find original position for node {dragged_node_id}.")
            return

        # 入力中の変更はキーパスで記録されているため、並びが変わる前に元の場所へ確定する
        new_ids = self._apply_pending_edit([dragged_node_id, target_id], e.page)
        if new_ids is None:
            return
        dragged_node_id, target_id = new_ids

        # 元の位置情報を取得
        original_parent_id, original_index = self.find_node_parent_and_index(dragged_node_id)

        # 入れ子のJSONでは、元データの中で直接移動する
        nested_view = self.data_manager is not None and self.data_manager.is_nested_view()
        if nested_view:
            movable = self.data_manager.move_nested_node(dragged_node_id, target_type, target_id)
        else:
            # ツリーのノードではない内部要素の前後や下には移動できない
            movable = target_id is None or self.find_node_parent_and_index(target_id)[1] is not None
        if not movable:
            print(f"[ERROR] Cannot move node {dragged_node_id} to {target_info}.")
            self._refresh_after_drop(e)
            NotificationSystem(e.page).show_error(t("error.cannot_move_here"))
            return
        if nested_view:
            self._refresh_after_drop(e)
            return

        # 元の親から削除
        if original_parent_id:
            if original_parent_id in self.app_state["children_map"]:
                try:
                    self.app_state["children_map"][original_parent_id].pop(original_index)
                    print(f"  Removed {dragged_node_id} from children_map of {original_parent_id}")
                except IndexError:
                     print(f"[WARNING] Index error removing {dragged_node_id} from children_map of {original_parent_id}")
            else:
                print(f"[WARNING] Original parent {original_parent_id} not found in children_map")
        else:
            try:
                self.app_state["root_ids"].pop(original_index)
                print(f"  Removed {dragged_node_id} from root_ids")
            except IndexError:
                print(f"[WARNING] Index error removing {dragged_node_id} from root_ids")

        # raw_dataの親子関係も更新
        children_key = self.app_state.get("children_key")
        id_key = self.app_state.get("id_key")
        if children_key and original_parent_id and id_key:
            original_parent_raw = next((item for item in self.app_state["raw_data"] 
                                    if isinstance(item, dict) and str(item.get(id_key)) == original_parent_id), None)
            if original_parent_raw and children_key in original_parent_raw and isinstance(original_parent_raw[children_key], list):
                try:
                    # IDの型（文字列か数値か）に合わせて削除
                    if any(isinstance(child, int) for child in original_parent_raw[children_key]):
                        try:
                            dragged_node_id_int = int(dragged_node_id)
                            original_parent_raw[children_key].remove(dragged_node_id_int)
                        except (ValueError, TypeError):
                            original_parent_raw[children_key].remove(dragged_node_id)
                    else:
                        original_parent_raw[children_key].remove(dragged_node_id)
                    print(f"  Removed {dragged_node_id} from raw_data children of {original_parent_id}")
                except ValueError:
                     print(f"[WARNING] Node {dragged_node_id} not found in raw_data children of {original_parent_id}")

        # 兄弟としてのドロップ処理
        if target_type == "sibling":
            insert_before_id = target_id
            target_parent_id, target_index = self.find_node_parent_and_index(insert_before_id) if insert_before_id else (None, len(self.app_state["root_ids"]))

            if target_index is None and insert_before_id is not None:
                 print(f"[ERROR] Cannot find insertion point for sibling before {insert_before_id}")
                 # UIManagerへ処理を委譲してツリービューを更新
                 if self.ui_manager and hasattr(self.ui_manager, "update_tree_view"):
                     self.ui_manager.update_tree_view()
                 else:
                     print("[WARNING] UIマネージャーが利用できないため、ツリービュー更新をスキップします")
                 return

            # children_mapを更新
            if target_parent_id:
                if target_parent_id not in self.app_state["children_map"]: 
                    self.app_state["children_map"][target_parent_id] = []
                self.app_state["children_map"][target_parent_id].insert(target_index, dragged_node_id)
                print(f"  Inserted {dragged_node_id} into children_map of {target_parent_id} at index {target_index}")
            else:
                self.app_state["root_ids"].insert(target_index, dragged_node_id)
                print(f"  Inserted {dragged_node_id} into root_ids at index {target_index}")

            # raw_dataも更新
            if children_key and target_parent_id and id_key:
                target_parent_raw = next((item for item in self.app_state["raw_data"] 
                                       if isinstance(item, dict) and str(item.get(id_key)) == target_parent_id), None)
                if target_parent_raw:
                    if children_key not in target_parent_raw or not isinstance(target_parent_raw[children_key], list):
                        target_parent_raw[children_key] = []
                    
                    # IDの型（文字列か数値か）に合わせて挿入
                    node_id_to_insert = dragged_node_id
                    if target_parent_raw[children_key] and any(isinstance(child, int) for child in target_parent_raw[children_key]):
                        try:
                            node_id_to_insert = int(dragged_node_id)
                        except (ValueError, TypeError):
                            print(f"[WARNING] Could not convert {dragged_node_id} to int for raw_data children")
                    
                    safe_target_index = min(target_index, len(target_parent_raw[children_key]))
                    target_parent_raw[children_key].insert(safe_target_index, node_id_to_insert)
                    print(f"  Inserted {node_id_to_insert} into raw_data children of {target_parent_id} at index {safe_target_index}")

            # 深さを再計算して更新
            new_depth = self.get_node_depth(dragged_node_id)
            original_depth = self.get_node_depth(dragged_node_id, visited=set())
            if new_depth is not None and original_depth != new_depth:
                 print(f"  Updating depth for {dragged_node_id} from {original_depth} to {new_depth}")
                 self.update_node_depth_recursive(dragged_node_id, new_depth)

        # 親としてのドロップ処理
        elif target_type == "parent":
            new_parent_id = target_id

            # children_mapを更新
            if new_parent_id not in self.app_state["children_map"]: 
                self.app_state["children_map"][new_parent_id] = []
            self.app_state["children_map"][new_parent_id].append(dragged_node_id)
            print(f"  Appended {dragged_node_id} to children_map of {new_parent_id}")

            # raw_dataも更新
            if children_key and id_key:
                new_parent_raw = next((item for item in self.app_state["raw_data"] 
                                    if isinstance(item, dict) and str(item.get(id_key)) == new_parent_id), None)
                if new_parent_raw:
                    if children_key not in new_parent_raw or not isinstance(new_parent_raw[children_key], list):
                        new_parent_raw[children_key] = []
                    
                    # IDの型（文字列か数値か）に合わせて追加
                    node_id_to_append = dragged_node_id
                    if new_parent_raw[children_key] and any(isinstance(child, int) for child in new_parent_raw[children_key]):
                        try:
                            node_id_to_append = int(dragged_node_id)
                        except (ValueError, TypeError):
                            print(f"[WARNING] Could not convert {dragged_node_id} to int for raw_data children")
                    
                    new_parent_raw[children_key].append(node_id_to_append)
                    print(f"  Appended {node_id_to_append} to raw_data children of {new_parent_id}")

            # 深さを再計算して更新
            new_parent_depth = self.get_node_depth(new_parent_id)
            if new_parent_depth is not None:
                new_depth = new_parent_depth + 1
                print(f"  Updating depth recursively for {dragged_node_id} starting from {new_depth}")
                self.update_node_depth_recursive(dragged_node_id, new_depth)
            else:
                print(f"[WARNING] Could not determine depth for new parent {new_parent_id}. Depth update skipped.")

        # raw_dataの順序を再構築
        self.reorder_raw_data()

        # ID自動整列機能の実行（ドラッグ終了後に自動的にIDを振り直し）
        target_parent_id = None
        if target_type == "sibling":
            # 兄弟ノードとしてドロップされた場合は、その親のIDを取得
            target_parent_id, _ = self.find_node_parent_and_index(target_id) if target_id else (None, None)
        elif target_type == "parent":
            # 親ノードとしてドロップされた場合は、そのノードのIDを使用
            target_parent_id = new_parent_id
        else:
            # 不明なターゲットタイプの場合はルートノードとして扱う
            target_parent_id = None
        
        # 自動連番機能の実行（オプション確認）
        if self.app_state.get("auto_renumber_enabled", True):  # デフォルトは有効
            # ターゲット親ノード配下の子ノードをデバッグ出力
            children = self.app_state["children_map"].get(target_parent_id, []) if target_parent_id is not None else self.app_state["root_ids"]
            
            # ID自動整列処理を実行
            print(f"[UPDATE] ID自動整列処理を開始します - 親ノードID: {target_parent_id}")
            updated_ids = self.realign_sibling_ids(target_parent_id)
            print(f"[UPDATE] ID自動整列処理が完了しました - 更新されたノード数: {updated_ids}")
            
            if updated_ids > 0:
                print(f"[UPDATE] ドラッグ後のID自動整列: {updated_ids}個のノードIDを更新しました")
                # 通知システムを使用して成功メッセージを表示
                notification_system = self.app_state.get("notification_system")
                if notification_system:
                    notification_system.show_info(t("notification.auto_align_ids").format(count=updated_ids))
            else:
                print("[WARNING] ID自動整列: 更新するノードがありませんでした")
            
            # 元の親の兄弟も再整列（兄弟移動の場合）
            if target_type == "sibling" and original_parent_id != target_parent_id:
                original_updated = self.realign_sibling_ids(original_parent_id)
                if original_updated > 0:
                    print(f"[OK] 元親の自動連番実行: {original_updated}個のIDを更新しました")

        self._refresh_after_drop(e)

    def _apply_pending_edit(self, node_ids: List[Optional[str]], page: ft.Page) -> Optional[List[Optional[str]]]:
        """
        詳細フォームで入力中の変更をデータに確定する

        Args:
            node_ids: 移動に関わるノードのID
            page: 通知を表示するページ

        Returns:
            確定後のノードID。確定できない場合は理由を通知してNone
        """
        form_manager = self.app_state.get("form_manager")
        if not form_manager or not self.app_state.get("selected_node_id") or not self.app_state.get("edit_buffer"):
            return node_ids

        nodes = [self.app_state["data_map"].get(node_id) for node_id in node_ids]
        applied, errors = form_manager.apply_edit_buffer_to_data()
        if not applied:
            NotificationSystem(page).show_error(" ".join(errors.values()))
            return None

        # IDを変更していた場合は、変更後のIDで移動する
        new_ids = {id(node): node_id for node_id, node in self.app_state["data_map"].items()}
        return [new_ids.get(id(node), node_id) for node_id, node in zip(node_ids, nodes)]

    def _refresh_after_drop(self, e: ft.ControlEvent) -> None:
        """ツリー・検索結果・開いているフォームを、移動後の並びとIDに合わせる"""
        if self.ui_manager:
            self.ui_manager.update_tree_view()

        search_manager = self.app_state.get("search_manager")
        if search_manager:
            search_manager.update_search_index()

        form_manager = self.app_state.get("form_manager")
        if form_manager and self.app_state.get("selected_node_id"):
            form_manager.update_detail_form(self.app_state["selected_node_id"])

        self.on_drag_hover(e, False, is_node=(e.control.data.get("target_type") == "parent"))
    
    def remove_node_from_parent(self, node_id: str) -> bool:
        """
        ノードを現在の親から削除する
        
        Args:
            node_id: 削除するノードのID
            
        Returns:
            削除が成功した場合はTrue
        """
        # 全親子関係をチェック
        for parent_id, children in self.app_state["children_map"].items():
            if node_id in children:
                # ノードを親からの参照リストから削除
                self.app_state["children_map"][parent_id] = [c for c in children if c != node_id]
                return True
        
        return False
    
    def on_drag_start(self, e: ft.ControlEvent):
        """
        ドラッグ開始時の処理
        
        Args:
            e: ドラッグイベントのControlEvent
        """
        # ドラッグ中のノードIDを保存
        self.app_state["dragging_node_id"] = e.control.data
    
    def on_drag_end(self, e: ft.ControlEvent):
        """
        ドラッグ終了時の処理
        
        Args:
            e: ドラッグイベントのControlEvent
        """
        # ドラッグ中のノードIDをリセット
        self.app_state["dragging_node_id"] = None

    def parse_node_id(self, node_id: Union[str, int]) -> Tuple[str, Optional[int]]:
        """
        ノードIDをプレフィックスと末尾の数値部分に分離する
        
        Args:
            node_id: 解析対象のノードID（文字列または数値）
            
        Returns:
            tuple: (prefix, number) の形式。数値部分がない場合は number=None
        """
        import re
        
        if node_id is None:
            return "", None
            
        # 数値型の場合は直接処理
        if isinstance(node_id, int):
            return "", node_id
            
        # 文字列化
        node_id_str = str(node_id)
        
        # 整数値だけの文字列の場合
        if node_id_str.isdigit():
            return "", int(node_id_str)
            
        # 正規表現パターン: 文字列の末尾にある数字をキャプチャ
        match = re.search(r'^(.*?)(\d+)$', node_id_str)
        if match:
            prefix, number_str = match.groups()
            return prefix, int(number_str)
        
        # 数値部分が見つからない場合
        return node_id_str, None

    def group_sibling_nodes_by_prefix(self, sibling_ids: List[Union[str, int]]) -> Dict[str, List[Union[str, int]]]:
        """
        兄弟ノードをプレフィックスごとにグループ化する
        
        数値部分を持つIDのみをグループ化し、数値型IDと文字列型IDの混在にも対応
        
        Args:
            sibling_ids: 同じ親を持つノードIDのリスト
            
        Returns:
            dict: プレフィックスをキーとしたノードIDグループの辞書
        """
        from collections import defaultdict
        groups = defaultdict(list)
        
        
        for i, node_id in enumerate(sibling_ids):
            if node_id is None:
                print(f"  [WARNING] 警告: ノードID[{i}]がNoneです")
                continue
            
            # 型の確認と処理
            prefix, number = self.parse_node_id(node_id)
            
            if number is not None:  # 数値部分があるIDのみグループ化
                print(f"  [OK] ノードID '{node_id}' をグループ化: プレフィックス='{prefix}', 数値部分={number}")
                groups[prefix].append(node_id)
            else:
                print(f"  ⏩ ノードID '{node_id}' は数値部分がないためグループ化しません")
        
        # 特殊なケース: 数値型IDと数値文字列IDの両方が空プレフィックスグループに存在する場合
        if "" in groups and len(groups[""]) > 1:
            # 数値型IDと文字列型IDが混在していないか確認
            numeric_ids = groups[""]
            has_mixed_types = any(isinstance(id, int) for id in numeric_ids) and any(isinstance(id, str) for id in numeric_ids)
            
            if has_mixed_types:
                print(f"  [UPDATE] 数値型IDと文字列型IDが混在しているため、文字列に統一します: {numeric_ids}")
                # 全て文字列に統一
                string_ids = [str(id) for id in numeric_ids]
                groups[""] = string_ids
        
        # グループ化結果を返す
        return groups

    def realign_sibling_ids(self, parent_id: Optional[Union[str, int]] = None) -> int:
        """
        兄弟ノード（同じ親を持つノード）のIDを自動的に振り直す
        
        同じプレフィックスを持つノードのグループごとに、表示順に沿って連番を振り直します。
        グループ内のIDは一度に置き換え、グループ外のノードとIDが重なる場合は振り直しません。
        
        Args:
            parent_id: 親ノードのID (Noneの場合はルートノードを処理)
            
        Returns:
            int: 更新されたノードの数
        """
        updated_count = 0
        
        try:
            # 対象ノードのリストを取得（コピーで作業）
            if parent_id is None:
                siblings = self.app_state["root_ids"].copy()
                print(f"[UPDATE] ルートノードのID自動整列を開始: {len(siblings)}個のノード")
            else:
                siblings = self.app_state["children_map"].get(str(parent_id), []).copy()
                print(f"[UPDATE] 親ノード '{parent_id}' の子ノードID自動整列を開始: {len(siblings)}個のノード")
            
            # ノードが少なすぎる場合は処理しない
            if len(siblings) < 2:
                return 0
            
            # プレフィックスでグループ化
            groups = self.group_sibling_nodes_by_prefix(siblings)
            print(f"  [OK] {len(groups)}個のプレフィックスグループを検出: {list(groups.keys())}")
            
            # 各グループでIDを振り直し
            for prefix, node_ids in groups.items():
                # 1つしかない場合は振り直し不要
                if len(node_ids) < 2:
                    print(f"  ⏩ プレフィックス '{prefix}' のノードは1つしかないため処理をスキップ: {node_ids}")
                    continue
                    
                
                # 表示順通りに1から始まる連番を振る
                new_ids = {node_id: f"{prefix}{i + 1}" for i, node_id in enumerate(node_ids)}
                
                if self.data_manager and self.data_manager.rename_nodes(new_ids):
                    updated_count += sum(1 for old_id, new_id in new_ids.items() if old_id != new_id)
                else:
                    print(f"  [WARNING] 他のノードとIDが重なるため、振り直しをスキップします: {new_ids}")
            
            print(f"[UPDATE] ID自動整列完了: {updated_count}個のノードを更新")
            return updated_count
            
        except Exception as e:
            print(f"[ERROR] ID再整列エラー: {e}")
            import traceback
            print(traceback.format_exc())
            return 0

    def on_lock_change(self, e):
        """
        ドラッグ&ドロップロック状態の変更処理
        
        Args:
            e: チェックボックス変更イベント
        """
        try:
            lock_value = e.control.value
            self.app_state["tree_drag_locked"] = lock_value
            
            print(f"[LOCK] ドラッグ&ドロップロック状態変更: {lock_value}")
            
            # UIの更新が必要な場合はUIManagerを使用
            ui_manager = self.app_state.get("ui_manager")
            if ui_manager:
                # ツリービューの更新を要求（ドラッグ&ドロップの有効/無効を反映）
                ui_manager.update_tree_view()
                
            # ページ更新
            if self.page:
                self.page.update()
                
        except Exception as ex:
            print(f"[ERROR] ロック変更処理エラー: {ex}")


def create_drag_drop_manager(app_state: Dict[str, Any], ui_controls: Dict[str, Any], page: Optional[ft.Page] = None) -> DragDropManager:
    """DragDropManagerのインスタンスを作成する工場関数"""
    drag_drop_manager = DragDropManager(app_state, ui_controls, page)
    app_state["drag_drop_manager"] = drag_drop_manager
    return drag_drop_manager
