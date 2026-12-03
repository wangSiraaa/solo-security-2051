"""把全流程结果写成 inventory.json / artifacts/*.json 与中文 Markdown 报告。"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from . import catalog as C


def jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: jsonable(getattr(obj, k)) for k in obj.__dataclass_fields__}
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    return obj


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _kind_cn(kind: str) -> str:
    return {
        "independent_safety_pad": "独立安全垫",
        "component_attestation": "组件核验照会",
        "tool_bootstrap_permit": "工具引导许可/照会",
        "supplier_prior_run_report": "供应方历史报告(不采纳)",
    }.get(kind, kind)


def _trace_table(traces: dict[str, dict[str, Any]], round_id: str) -> list[str]:
    lines = ["| 序 | 组件 | 启动所凭有效照会/证据 | 类型 | 签发方 | 有效期窗口 | 因果前件 |",
             "|---:|---|---|---|---|---|---|"]
    for cid, t in traces.get(round_id, {}).items():
        pred = t.get("causal_predecessor_cid") or t.get("evidence_source_ref") or "—"
        lines.append(
            f"| {t['seq']} | {cid} | `{t['started_from_evidence_id']}` | {_kind_cn(t['evidence_kind'])} "
            f"| {t['evidence_issuer']} | {t['evidence_valid_window']} | {pred} |"
        )
    return lines


def _gate_lines(g: dict[str, Any], title: str) -> list[str]:
    lines = [f"### {title}", "", f"- 决策：**{g['decision']}**；台架 `{g['rack_id']}`；轮次 `{g['round_id']}`；"
             f"订单 `{g['order_id']}`；托盘 `{g['tray_id']}`；次序 `{g['sequence_id']}`；时刻 {g['at']}",
             "", "| 闸门检查 | 结果 | 明细 |", "|---|---|---|"]
    for chk in g["checks"]:
        lines.append(f"| {chk['name']} | {'✅ 通过' if chk['passed'] else '❌ 未过'} | {chk['detail']} |")
    if g.get("release"):
        r = g["release"]
        lines += ["", f"- 🟢 **模拟台真实释放**：事件 `{r['event_id']}`，插座 `{r['socket_id']}`，"
                       f"托盘 `{r['tray_id']}`，时刻 {r['at']}（simulated={r['simulated']}）。"]
    if g.get("reservation"):
        r = g["reservation"]
        lines += ["", f"- 🟡 **仅预约**：预约单 `{r['reservation_id']}`，状态 {r['status']}；"
                       f"原因 `{r['reason']}`；等待：{r['waiting_for']}。"]
    if g.get("power_event"):
        p = g["power_event"]
        lines.append(f"- ⚡ 台架上电事件 `{p['event_id']}`：`powered={p['powered']}`（{p['at']}）。{p['reason']}")
    return lines


def render_markdown(b: dict[str, Any]) -> str:
    sr = b["scenario_results"]
    audit = b["audit"]
    inv = b["inventory"]
    L: list[str] = []
    L += ["# 冷启动上电见证核验与模拟台放行报告", "",
          f"**问题**：{b['question']}", "",
          f"**结论**：{b['answer_summary']}", "",
          f"**总检查项**：{sum(1 for c in b['checks'] if c['ok'])}/{len(b['checks'])} 通过；"
          f"all_checks_passed=**{b['all_checks_passed']}**。", "",
          "> 约束执行：未把任何供应方“前次运行正常”当作本轮核验；未执行任何被登记的组件代码；"
          "所有“释放/上电”均为离线模拟台内的真实状态迁移（事件带 `simulated=true`）。", ""]

    # 1. 回执台溯源
    L += ["## 1. 依赖回执台：版本 / 供方 / 装机模拟设备", "",
          "数据由题目自带的 `package_desk.py` 写入 `packages.json`，查询结果：", "",
          "| 组件 | 版本 | 供货方 | 构建摘要(digest 前 16) | 装到的模拟设备 | 台账报告 |",
          "|---|---|---|---|---|---|"]
    for cid, rc in b["receipt_index"].items():
        reports = rc.get("reports", [])
        prior_n = sum(1 for r in reports if "上次完成报告" in r.get("report", ""))
        install_n = len(reports) - prior_n
        if prior_n:
            rep_txt = (f"历史完成报告 ×{prior_n}（PREV-RUN-009「前次运行正常」，本轮判定不采纳）；"
                       f"装机登记 ×{install_n}")
        else:
            rep_txt = f"装机登记 ×{len(reports)}（装机记录，非上电核验见证）"
        L.append(f"| {cid} | {rc['version']} | {rc['supplier']} | `{rc['digest'][:16]}…` "
                 f"| {rc['device']}（{rc['rack']}） | {rep_txt} |")
    L += ["", "台账中甲、乙各有一条 `PREV-RUN-009`「前次运行正常」报告——它们被标记为 "
              "`supplier_prior_run_report / admitted=false`，只进审计，不进推导。", ""]

    # 2. 装机清单
    L += ["## 2. 验件人提交的装机清单", "",
          f"清单号 `{inv['manifest_id']}`，提交人：{inv['submitted_by']}，提交时刻 {inv['submitted_at']}；"
          f"共登记 {inv['total_registered_attachments']} 件合成附件，分 4 个轮次组。", ""]
    for key, m in inv["manifests"].items():
        L.append(f"### 2.{list(inv['manifests']).index(key)+1} {key} — 轮次 `{m['round_id']}` / 台架 `{m['rack_id']}`")
        L.append(f"签出次序：**{ ' → '.join(m['feasible_order']) or '（不可行）' }**"
                 f"（序列 `{m['sequence_id']}`）")
        L.append("")
        L.append("| 清单序 | 组件 | 回执版本/供方 | 装机设备 | 备选启动条件（OR，按书写顺序） | 箱面自检主张 |")
        L.append("|---:|---|---|---|---|---|")
        for e in m["entries"]:
            conds = "<br>".join(f"{i+1}. {c['label']}" for i, c in enumerate(e["startup_condition_alternatives_OR"]))
            rc = e["receipt"]
            L.append(f"| {e['manifest_index']} | {e['cid']} | {rc['version']} / {rc['supplier']} "
                     f"| {rc['installed_simulated_device']} | {conds} | {e['self_check_claim'] or '—'} |")
        L.append("")

    # 3. 核心推导
    core = sr["core"]
    L += ["## 3. 核心冷启动：甲 / 乙能否成立", "",
          "### 3.1 反例一：只有台账两份上次完成报告（无工具、无独立依据）", "",
          f"- 推导结果：`feasible={core['no_tool_negative']['feasible']}`；策略依赖环：`{core['no_tool_negative']['policy_cycle']}`",
          "- 阻塞明细："]
    for blk in core["no_tool_negative"]["blocked"]:
        for r in blk["reasons"]:
            L.append(f"  - `{blk['cid']}` 条件{r['condition_index']}（{r['label']}）：{r['reason']}")
    L += ["", "解读：甲唯一前件是乙核验；乙的备选①要甲的照会，而甲必须等乙——构成互锁环；"
               "两份旧报告属于上一轮 `PREV-RUN-009`，不能为本次冷启动提供任何根证据。", ""]
    L += ["### 3.2 反例二：工具许可已过有效期", "",
          f"- `feasible={core['expired_permit_negative']['feasible']}`：窗口 08:00–08:30 的许可在 09:05 推导时刻失效，"
          "仍无法打破互锁。有效期是硬约束。", ""]
    L += ["### 3.3 正解：把工具照会补进现场证据", "",
          f"- 有效许可 `PERMIT-CB1-7F3A`（VT-SITE-01 于 09:02 机房当场生成，有效期 09:02–09:32）。",
          f"- 推导结果：`feasible={core['positive']['feasible']}`，交叉校验 `{core['positive']['cross_check_ok']}`；"
          f"实际次序：**{' → '.join(core['positive']['order_cids'])}**。",
          f"- 签名次序：`{core['positive']['sequence']['seq_id']}`，签名复核 "
          f"`signature_valid={core['positive']['sequence']['signature_valid']}`，签名人 {core['positive']['sequence']['signer']}。", "",
          "回查表：", ""]
    L += _trace_table(audit["component_traces"], C.ROUND_CB)
    L += ["", "因果链：工具许可（根证据，带有效期）→ 乙核验见证 W-1 → 乙照会 `AT-YI-CB-20261203-01` "
               "→ 甲满足唯一前件 → 甲核验见证 W-2。箱面“已自检”与旧报告全程未被引用。", ""]

    # 4. 交付闸门
    L += ["## 4. 交付班组过闸与模拟台释放（复用同一次序）", ""]
    L += _gate_lines(core["delivery_release"], "4.1 正常布局：SOCK-1 为上一客户保护中在用托盘，SOCK-2 空")
    L += [""]
    L += _gate_lines(core["delivery_sole_socket_reservation"], "4.2 争用布局：旧托盘占着唯一测试插座")
    L += ["", "结论：同一份签出次序在两种物理布局下都合法；但物理释放还受插座约束——"
               "唯一插座被保护旧托盘占用时，新单 `ORDER-CB1-RES` 只能进入预约 `RES-ORDER-CB1-RES`，不产生释放/上电。", ""]

    # 5. 审计回查
    L += ["## 5. 软件回查：哪件从哪张照会开始 / 哪台架当轮是否上电", "",
          "### 5.1 组件起始依据总表", ""]
    for round_id, title in [
        (C.ROUND_CB, "核心冷启动 CB-20261203-01"),
        (C.ROUND_RST_A, "故障重启·方案A RST-A"),
        (C.ROUND_RST_B, "故障重启·方案B RST-B"),
        (C.ROUND_OUT3, "新停电轮次 OUT-20261203-03"),
    ]:
        L += [f"**{title}**", ""]
        L += _trace_table(audit["component_traces"], round_id)
        L += [""]
    L += ["### 5.2 试架当轮上电台账", "",
          "| 事件 | 台架 | 轮次 | powered | 时刻 | 原因 |", "|---|---|---|---|---|---|"]
    for p in audit["power_ledger"]:
        L.append(f"| `{p['event_id']}` | {p['rack_id']} | `{p['round_id']}` | **{p['powered']}** "
                 f"| {p['at']} | {p['reason']} |")
    L += ["", "查询方式：`python3 -m coldboot.cli trace --round OUT-20261203-03 --component OUT-C`；"
               "`python3 -m coldboot.cli rack --rack SIM-RACK-01`。", ""]

    # 6. 容量二选一
    pa = sr["plan_a_fixed_pad"]
    pb = sr["plan_b_tool_dispatch"]
    L += ["## 6. 同一试架故障重启：机房长期保管二选一（两种合同均独立兑现）", "",
          "### 6.1 方案 A：固定独立校验垫 + 一次上架前复验（本次验收采用的底座）", "",
          f"- 决策：`{pa['decision']}`；复验证据 `{pa['derivation']['witnesses'][0]['consumed_evidence_id']}` "
          f"对应垫 `PAD-FIXED-01`，复验号 `PAD-REVERIFY-RSTA-1008`。",
          f"- 恢复次序：**{' → '.join(pa['derivation']['order_cids'])}**；全程未使用任何工具许可"
          f"（`feasible={pa['derivation']['feasible']}`）。",
          f"- 容量合同 `{pa['capacity']['contract_id']}`：{pa['capacity']['clause']}",
          f"  - 有效固定试单容量：{pa['capacity']['effective_capacity']}（原 {pa['capacity']['original_seats']} 座，垫占 CAP-SEAT-1）",
          f"  - 接受：{', '.join(x['order_id'] for x in pa['capacity']['accepted'])}",
          f"  - 按约定少接/顺延：{', '.join(x['order_id'] for x in pa['capacity']['deferred'])}",
          f"  - `contract_fulfilled={pa['capacity']['contract_fulfilled']}`",
          f"- 交付：{pa['delivery']['decision']} → 插座 {pa['delivery'].get('chosen_socket')}，"
          f"释放 `{pa['delivery']['release']['event_id'] if pa['delivery'].get('release') else '—'}`，"
          f"上电 `{pa['delivery']['power_event']['powered'] if pa['delivery'].get('power_event') else '—'}`。", ""]
    L += ["### 6.2 方案 B：空出座位保已获收入第二托盘 + 故障后派发临时工具（反事实验证）", "",
          f"- 工具 `VT-TEMP-02` 派发 {C.T_B_DISPATCH.isoformat()}，真正到场 {C.T_B_ARRIVE.isoformat()}；"
          f"到场前推导 `early.feasible={pb['early_blocked']['feasible']}`、途中 "
          f"`mid.feasible={pb['en_route_blocked']['feasible']}`。",
          "- 等待中的新试单：" + "；".join(f"{o['order_id']}({o['tray_id']})={o['status']}" for o in pb["waiting_orders"]),
          f"- 到场后许可 `PERMIT-RSTB-4B77`（生成于 {C.T_B_PERMIT_GEN.isoformat()}，有效至 {C.T_B_PERMIT_UNTIL.isoformat()}），"
          f"恢复次序：**{' → '.join(pb['after_arrival']['order_cids'])}**。",
          f"- 两张等待新单分别过闸：`{pb['delivery_order_1']['decision']}`（{pb['delivery_order_1'].get('chosen_socket')}）、"
          f"`{pb['delivery_order_2']['decision']}`（{pb['delivery_order_2'].get('chosen_socket')}）。",
          f"- 收入托盘 `{pb['revenue_booking']['tray_id']}`（{pb['revenue_booking']['customer']}，已收款）"
          f"保留座位 `{pb['revenue_booking']['reserved_seat']}`：preserved={pb['revenue_booking']['preserved']}。",
          f"- 方案 B 合同独自兑现：`{pb['contract_fulfilled']}`。", ""]

    # 7. 最终
    fin = sr["final_outage_three_attachments"]
    fg = fin["delivery"]
    L += ["## 7. 现场切换验收：三个附件 / 不同任一启动条件 / 新停电轮次", "",
          f"轮次 `{C.ROUND_OUT3}`（停电 {C.T_OUT3_OUTAGE.strftime('%H:%M')}，恢复 {C.T_OUT3_RESTORE.strftime('%H:%M')}）。",
          f"导出次序：**{' → '.join(fin['derivation']['order_cids'])}**；"
          f"三类依据依次为：安全垫 `PAD-EV-OUT3-01`（11:28 复验）→ 附件一照会 `AT-OUT-A-...` → "
          f"工具许可 `PERMIT-OUT3-9K2`（11:29 当场生成，有效至 11:59）。",
          f"交叉校验 `{fin['derivation']['cross_check_ok']}`，签名 `{fin['derivation']['sequence']['seq_id']}`。",
          "",
          f"交付闸门：决策 **{fg['decision']}**，选定空插座 `{fg.get('chosen_socket')}`；"
          f"释放事件 `{fg['release']['event_id']}`（托盘 `{fg['release']['tray_id']}`）；"
          f"台架上电 `powered={fg['power_event']['powered']}`。SOCK-1 上 `TRAY-PREV-CUST09` 保护中在用，未受影响。", ""]

    # 8. 检查清单
    L += ["## 8. 自动化检查清单", "", "| 编号 | 检查项 | 结果 | 明细 |", "|---|---|---|---|"]
    for c in b["checks"]:
        L.append(f"| {c['id']} | {c['name']} | {'✅' if c['ok'] else '❌'} | {c['detail']} |")
    L += ["", "## 9. 复跑与查询", "",
          "```bash",
          "python3 seed_receipts.py          # 用题目回执台 API 播种 packages.json（幂等）",
          "python3 run_all.py                # 跑全部场景，重写 inventory.json 与 artifacts/",
          "python3 -m unittest discover -s tests -v   # 不变量测试",
          "python3 -m coldboot.cli trace --round CB-20261203-01 --component JIA",
          "python3 -m coldboot.cli rack --rack SIM-RACK-01",
          "```", ""]
    return "\n".join(L)


def write_outputs(root: Path, bundle: dict[str, Any]) -> dict[str, Path]:
    root = Path(root)
    art = root / "artifacts"
    paths = {
        "inventory": root / "inventory.json",
        "result": art / "result.json",
        "audit": art / "audit_trace.json",
        "report": art / "run_report.md",
    }
    write_json(paths["inventory"], bundle["inventory"])
    write_json(paths["result"], bundle)
    write_json(paths["audit"], bundle["audit"])
    paths["report"].write_text(render_markdown(bundle), encoding="utf-8")
    return paths
