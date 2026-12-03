"""命令行入口：

    python3 -m coldboot.cli run                 # 跑完整流程并写出产物
    python3 -m coldboot.cli seed                # 只播种回执台账 packages.json
    python3 -m coldboot.cli manifest            # 打印装机清单路径
    python3 -m coldboot.cli trace --round R --component C
    python3 -m coldboot.cli rack --rack SIM-RACK-01 [--round R]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import desk
from .audit import query_component_trace, query_rack_power
from .scenario import run_full

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AUDIT_PATH = PROJECT_ROOT / "artifacts" / "audit_trace.json"
INVENTORY_PATH = PROJECT_ROOT / "inventory.json"


def _load_audit(path: Path | None = None) -> dict:
    p = path or AUDIT_PATH
    if not p.exists():
        raise SystemExit(f"未找到审计文件 {p}，请先运行：python3 -m coldboot.cli run")
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_run(_args: argparse.Namespace) -> int:
    bundle, paths = run_full(PROJECT_ROOT)
    print("=" * 78)
    print("冷启动核验全流程完成")
    print("=" * 78)
    print(f"结论：{bundle['answer_summary']}")
    print("-" * 78)
    for c in bundle["checks"]:
        mark = "✅" if c["ok"] else "❌"
        print(f"{mark} [{c['id']:>9}] {c['name']}")
    print("-" * 78)
    print(f"检查通过：{sum(1 for c in bundle['checks'] if c['ok'])}/{len(bundle['checks'])}")
    print("产物：")
    for key, p in paths.items():
        print(f"  - {key:<9} {p}")
    if not bundle["all_checks_passed"]:
        print("\n存在未通过检查项：", file=sys.stderr)
        for c in bundle["checks"]:
            if not c["ok"]:
                print(f"  ❌ {c['id']} {c['name']} :: {c['detail']}", file=sys.stderr)
        return 1
    print("\n全部检查通过。完整中文报告见 artifacts/run_report.md")
    return 0


def cmd_seed(_args: argparse.Namespace) -> int:
    book = desk.ensure_seeded(PROJECT_ROOT / "packages.json")
    print(f"回执台账已就绪：{PROJECT_ROOT / 'packages.json'}（{len(book.get('components', []))} 个构建版本）")
    for cid, rc in desk.receipt_index(book).items():
        print(f"  {cid:<7} {rc['name']} {rc['version']} <- {rc['supplier']} -> {rc['device']}")
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    if args.raw:
        print(INVENTORY_PATH.read_text(encoding="utf-8"))
        return 0
    print(f"装机清单（验件人提交件）：{INVENTORY_PATH}")
    if INVENTORY_PATH.exists():
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        for key, m in inv["manifests"].items():
            print(f"  - {key}: round={m['round_id']} order={' -> '.join(m['feasible_order'])} "
                  f"({len(m['entries'])} 件)")
    else:
        print("  （尚未生成，请先运行 run）")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    audit = _load_audit(Path(args.audit) if args.audit else None)
    t = query_component_trace(audit, args.round, args.component)
    if t is None:
        print(f"未找到 {args.round}/{args.component} 的起始照会记录", file=sys.stderr)
        return 2
    print(json.dumps(t, ensure_ascii=False, indent=2))
    return 0


def cmd_rack(args: argparse.Namespace) -> int:
    audit = _load_audit(Path(args.audit) if args.audit else None)
    events = query_rack_power(audit, args.rack, args.round)
    if not events:
        print(f"未找到台架 {args.rack}" + (f" 轮次 {args.round} 的上电记录" if args.round else " 的上电记录"),
              file=sys.stderr)
        return 2
    print(json.dumps(events, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="coldboot", description="冷启动上电见证核验与模拟台架放行")
    sub = parser.add_subparsers(dest="action")

    p_run = sub.add_parser("run", help="运行完整场景并写出全部产物")
    p_run.set_defaults(func=cmd_run)

    p_seed = sub.add_parser("seed", help="播种依赖回执台 packages.json")
    p_seed.set_defaults(func=cmd_seed)

    p_man = sub.add_parser("manifest", help="查看装机清单")
    p_man.add_argument("--raw", action="store_true", help="输出 inventory.json 原文")
    p_man.set_defaults(func=cmd_manifest)

    p_tr = sub.add_parser("trace", help="回查某组件从哪张有效照会开始")
    p_tr.add_argument("--round", required=True)
    p_tr.add_argument("--component", required=True)
    p_tr.add_argument("--audit", default=None)
    p_tr.set_defaults(func=cmd_trace)

    p_rk = sub.add_parser("rack", help="回查某台试架当次是否上电")
    p_rk.add_argument("--rack", required=True)
    p_rk.add_argument("--round", default=None)
    p_rk.add_argument("--audit", default=None)
    p_rk.set_defaults(func=cmd_rack)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        return cmd_run(argparse.Namespace())
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
