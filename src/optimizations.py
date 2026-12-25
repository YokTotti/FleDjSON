"""
optimizations.py
パフォーマンス最適化モジュール

大規模JSONデータの処理パフォーマンスを最適化するためのユーティリティ関数
および最適化されたデータ構造を提供します。
"""
from typing import Dict, List, Any, Optional, Set, Union, Tuple, Callable
import time
import functools
import weakref
from collections import defaultdict
import threading
from translation import get_translation_system

# 翻訳システムを取得
translation_system = get_translation_system()
t = translation_system.t

class CachedDataManager:
    """
    キャッシュを活用して効率的にデータを管理するクラス
    
    頻繁にアクセスされるデータをキャッシュすることで、
    パフォーマンスを向上させます。
    """
    
    def __init__(self, cache_size: int = 1000):
        """
        CachedDataManagerを初期化します。
        
        Args:
            cache_size (int): キャッシュするアイテム数の上限
        """
        self.cache_size = cache_size
        self._cache = {}
        self._access_count = defaultdict(int)
        self._lock = threading.RLock()
    
    def get(self, key: str, load_func: Callable[[], Any]) -> Any:
        """
        キーに対応するデータをキャッシュから取得します。
        キャッシュになければload_funcを使って取得しキャッシュします。
        
        Args:
            key (str): データのキー
            load_func (Callable[[], Any]): キャッシュミス時に呼び出される関数
            
        Returns:
            Any: キーに対応するデータ
        """
        with self._lock:
            if key in self._cache:
                self._access_count[key] += 1
                return self._cache[key]
                
            # キャッシュにない場合はロード
            value = load_func()
            
            # キャッシュが上限に達していたら、最もアクセス頻度の低いアイテムを削除
            if len(self._cache) >= self.cache_size:
                min_key = min(self._access_count, key=self._access_count.get)
                del self._cache[min_key]
                del self._access_count[min_key]
            
            # 新しいアイテムをキャッシュ
            self._cache[key] = value
            self._access_count[key] = 1
            
            return value
    
    def invalidate(self, key: str) -> None:
        """
        指定されたキーのキャッシュを無効化します。
        
        Args:
            key (str): 無効化するキー
        """
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                del self._access_count[key]
    
    def clear(self) -> None:
        """キャッシュをすべてクリアします。"""
        with self._lock:
            self._cache.clear()
            self._access_count.clear()

class TreeOptimizer:
    """
    ツリービューの描画を最適化するクラス
    
    ノードの展開・折りたたみ状態を追跡し、
    必要な部分だけを更新することでパフォーマンスを向上させます。
    """
    
    def __init__(self, ui_controls, app_state):
        """
        TreeOptimizerを初期化します。
        
        Args:
            ui_controls: UIコントロールの辞書
            app_state: アプリケーションの状態
        """
        self.ui_controls = ui_controls
        self.app_state = app_state
        self.expanded_nodes = weakref.WeakSet()
        self.visible_nodes = set()
        self.node_heights = {}
        self.node_depths = {}
        self.viewport_start = 0
        self.viewport_end = 0
        self.total_node_count = 0
    
    def initialize(self, root_ids, all_nodes):
        """
        ツリー構造を初期化します。
        
        Args:
            root_ids (List): ルートノードのIDリスト
            all_nodes (Dict): すべてのノードのマップ
        """
        self.root_ids = root_ids
        self.all_nodes = all_nodes
        self.expanded_nodes = set(root_ids)  # 文字列は弱参照できないため通常のsetを使用
        self.total_node_count = len(all_nodes)
        
        # ノードの深さを計算
        self._calculate_node_depths()
        
        # 最初は可視ノードを計算
        self._update_visible_nodes()
    
    def _calculate_node_depths(self):
        """すべてのノードの深さを計算します。"""
        self.node_depths = {}
        
        def calc_depth(node_id, depth):
            self.node_depths[node_id] = depth
            
            # 子ノードの深さを再帰的に計算
            children = self.app_state.get("children_map", {}).get(node_id, [])
            for child_id in children:
                calc_depth(child_id, depth + 1)
        
        # ルートノードから開始
        for root_id in self.root_ids:
            calc_depth(root_id, 0)
    
    def _update_visible_nodes(self):
        """現在表示されるべきノードを計算します。"""
        self.visible_nodes = set()
        
        def add_visible(node_id):
            self.visible_nodes.add(node_id)
            
            # ノードが展開されている場合、子ノードも可視
            if node_id in self.expanded_nodes:
                children = self.app_state.get("children_map", {}).get(node_id, [])
                for child_id in children:
                    add_visible(child_id)
        
        # ルートノードから開始
        for root_id in self.root_ids:
            add_visible(root_id)
    
    def expand_node(self, node_id):
        """
        ノードを展開します。
        
        Args:
            node_id: 展開するノードのID
            
        Returns:
            bool: 更新が必要な場合はTrue
        """
        if node_id in self.expanded_nodes:
            return False
            
        self.expanded_nodes.add(node_id)
        self._update_visible_nodes()
        return True
    
    def collapse_node(self, node_id):
        """
        ノードを折りたたみます。
        
        Args:
            node_id: 折りたたむノードのID
            
        Returns:
            bool: 更新が必要な場合はTrue
        """
        if node_id not in self.expanded_nodes:
            return False
            
        self.expanded_nodes.remove(node_id)
        self._update_visible_nodes()
        return True
    
    def is_node_expanded(self, node_id):
        """ノードが展開されているかどうかを返します。"""
        return node_id in self.expanded_nodes
    
    def is_node_visible(self, node_id):
        """ノードが現在表示されるべきかどうかを返します。"""
        return node_id in self.visible_nodes
    
    def set_viewport(self, start_index, end_index):
        """
        現在のビューポートの範囲を設定します。
        
        Args:
            start_index (int): 最初のインデックス
            end_index (int): 最後のインデックス
        """
        self.viewport_start = max(0, start_index)
        self.viewport_end = min(self.total_node_count, end_index)
    
    def get_viewport_nodes(self):
        """
        現在のビューポートに表示するノードを返します。
        
        Returns:
            List: 表示するノードのIDリスト
        """
        visible_list = sorted(
            self.visible_nodes, 
            key=lambda node_id: (self.node_depths.get(node_id, 0), node_id)
        )
        
        return visible_list[self.viewport_start:self.viewport_end]
    
    def optimize_tree_update(self, force_update=False):
        """
        ツリービューの更新を最適化します。
        
        Args:
            force_update (bool): 強制的に全体を更新するかどうか
            
        Returns:
            bool: 更新が実行された場合はTrue
        """
        if force_update:
            self._update_visible_nodes()
            return True
            
        # 可視ノードを更新
        self._update_visible_nodes()
        
        return True


def memoize(max_size=128, expiration=600):
    """
    関数の結果をキャッシュするデコレータ
    
    Args:
        max_size (int): キャッシュするアイテム数の上限
        expiration (int): キャッシュの有効期間（秒）
    """
    cache = {}
    timestamps = {}
    lock = threading.RLock()
    
    def decorating_function(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            key = str(args) + str(sorted(kwargs.items()))
            
            with lock:
                # 有効期限切れのキャッシュをクリア
                current_time = time.time()
                expired_keys = [k for k, t in timestamps.items() if current_time - t > expiration]
                for k in expired_keys:
                    cache.pop(k, None)
                    timestamps.pop(k, None)
                
                # キャッシュがあればそれを返す
                if key in cache:
                    timestamps[key] = current_time
                    return cache[key]
                
                # キャッシュがなければ関数を実行
                result = func(*args, **kwargs)
                
                # キャッシュが上限に達していたら、最も古いアイテムを削除
                if len(cache) >= max_size:
                    oldest_key = min(timestamps, key=timestamps.get)
                    cache.pop(oldest_key, None)
                    timestamps.pop(oldest_key, None)
                
                # 結果をキャッシュ
                cache[key] = result
                timestamps[key] = current_time
                
                return result
                
        return wrapper
        
    return decorating_function


# 性能測定用のデコレータ
def performance_log(label="Function"):
    """
    関数の実行時間を計測するデコレータ
    
    Args:
        label (str): ログに表示するラベル
    """
    def decorating_function(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            start_time = time.time()
            result = func(*args, **kwargs)
            end_time = time.time()
            print(f"[TIMER] {label} took {end_time - start_time:.4f} seconds")
            return result
        return wrapper
    return decorating_function