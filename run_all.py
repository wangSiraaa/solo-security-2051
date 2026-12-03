#!/usr/bin/env python3
"""一键运行：播种回执台 -> 冷启动核验 -> 交付放行 -> 容量合同 -> 最终三附件释放。

用法：python3 run_all.py
退出码 0 表示全部内置检查通过。
"""
from coldboot.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["run"]))
