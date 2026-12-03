#!/usr/bin/env python3
"""通过题目自带的依赖回执台 package_desk.py 播种 packages.json（幂等）。

登记内容：甲/乙与最终三个附件、方案 A/B 恢复批共 11 个合成版本的
版本、供方、64 位构建摘要、装机模拟设备，以及甲/乙两份 PREV-RUN-009
“上次完成报告”。
"""
from coldboot.cli import cmd_seed, build_parser

if __name__ == "__main__":
    args = build_parser().parse_args(["seed"])
    raise SystemExit(cmd_seed(args))
