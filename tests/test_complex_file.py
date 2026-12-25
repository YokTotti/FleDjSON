"""
test_complex_file.py
実際の複雑なJSONファイルで平坦化機能をテストする
"""
import unittest
import json
import os
from pathlib import Path

project_root = Path(__file__).parent.parent

from flatten_json import try_flatten_json, analyze_nested_structure

class TestComplexFile(unittest.TestCase):
    
    def setUp(self):
        # 複雑なネストされたJSONファイルのパス
        self.complex_file_path = os.path.join(
            project_root, "docs", "examples", "complex_nested_structure.json"
        )
        
        # JSONファイルを読み込む
        with open(self.complex_file_path, "r", encoding="utf-8") as f:
            self.complex_data = json.load(f)
    
    def test_analyze_complex_file(self):
        """複雑なファイルの構造分析をテスト"""
        analysis = analyze_nested_structure(self.complex_data[0])
        
        # 分析結果の検証
        self.assertEqual(analysis["format"], "object")
        self.assertTrue(analysis["has_nested_objects"])
        self.assertTrue(analysis["has_nested_arrays"])
        self.assertGreater(analysis["depth"], 0)
        self.assertGreater(analysis["estimated_node_count"], 5)
    
    def test_flatten_complex_file(self):
        """複雑なファイルの平坦化をテスト"""
        flattened_data, was_flattened = try_flatten_json(self.complex_data)
        
        # 平坦化の結果検証
        self.assertTrue(was_flattened)
        self.assertIsInstance(flattened_data, list)
        self.assertGreater(len(flattened_data), 10)
        
        # 主要なオブジェクトが存在することを確認（IDの前方一致で検索）
        org_obj = next((obj for obj in flattened_data if isinstance(obj.get("id"), str) and "org-" in obj.get("id")), None)
        self.assertIsNotNone(org_obj, "組織オブジェクトが見つかりません")
        
        # 部署オブジェクトの確認（パス名に 'departments' が含まれるものを検索）
        dept_obj = next((obj for obj in flattened_data if "_path" in obj and "departments" in obj["_path"]), None)
        self.assertIsNotNone(dept_obj, "部署オブジェクトが見つかりません")


if __name__ == "__main__":
    unittest.main()
