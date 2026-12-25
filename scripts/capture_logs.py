#!/usr/bin/env python3
"""ログキャプチャスクリプト"""
import subprocess
import sys
import time
from pathlib import Path

# アプリを起動してログをキャプチャ
proc = subprocess.Popen(
    ["uv", "run", "python", "src/main.py"],
    cwd=Path(__file__).resolve().parent.parent,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
    bufsize=1
)

# 3秒間ログを収集
start_time = time.time()
while time.time() - start_time < 3:
    line = proc.stdout.readline()
    if line:
        print(line.rstrip())

# プロセスを終了
proc.terminate()
proc.wait()