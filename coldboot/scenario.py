"""按题目叙事编排全部合成场景并执行核验、过闸、释放与合同兑现。

运行 ``run_full`` 会：播种回执台账 -> 核心甲/乙冷启动（含两个反例）->
单插座预约 -> 方案 A/B 故障重启合同演练 -> 新停电轮次三附件真实释放 ->
汇总检查清单、审计轨迹与装机清单，并写出 artifacts。
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from . import catalog as C
from . import desk
from .audit import build_component_traces
from .delivery import run_delivery_gate
from .model import (
    KIND_PAD,
    KIND_ATTEST,
    KIND_PERMIT,
    Component,
    Condition,
    CrewLicense,
    CapacitySeat,
    Evidence,
    RackLicense,
    SimulatedRack,
    SocketState,
)
from .planner import derive_sequence

KIND_MAP = {
    "pad": KIND_PAD,
    "independent_safety_pad": KIND_PAD,
    "attestation": KIND_ATTEST,
    "component_attestation": KIND_ATTEST,
    "tool": KIND_PERMIT,
    "tool_bootstrap_permit": KIND_PERMIT,
}

CREW = CrewLicense(
    crew_id=C.CREW_ID,
    name=C.CREW_NAME,
    license_id=C.CREW_LIC,
    valid_from=C.LIC_VALID_FROM,
    valid_until=C.LIC_VALID_UNTIL,
    authorized_racks=[C.RACK_01, C.RACK_02],
)


# ---- 构造辅助 ---------------------------------------------------------------

def build_component(cid: str, policy_spec: list[tuple[str, str, str]], index: int,
                    verify_seconds: int = 90) -> Component:
    r = C.RECEIPT_BY_CID[cid]
    return Component(
        cid=cid,
        name=r["label"],
        manifest_index=index,
        receipt_name=r["name"],
        receipt_version=r["version"],
        receipt_digest=C.receipt_digest(r["name"], r["version"], r["supplier"]),
        supplier=r["supplier"],
        device=r["device"],
        rack_id=r["rack"],
        label=r["label"],
        policy=[Condition(KIND_MAP[kind], ref, label) for kind, ref, label in policy_spec],
        verify_seconds=verify_seconds,
        code_ref=r.get("code_ref"),
        self_check_claim=r.get("self_check_claim", ""),
    )


def build_rack(layout: dict[str, Any], license_id: str) -> SimulatedRack:
    sockets = [SocketState(**s) for s in layout["sockets"]]
    seats = [CapacitySeat(**s) for s in layout.get("capacity_seats", [])]
    lic = RackLicense(layout["rack_id"], license_id, C.LIC_VALID_FROM, C.LIC_VALID_UNTIL)
    return SimulatedRack(layout["rack_id"], lic, sockets, seats)


def core_tool_evidence(expired: bool = False) -> Evidence:
    if expired:
        return Evidence(
            eid="PERMIT-CB1-EXPIRED",
            kind=KIND_PERMIT,
            issuer="校验工具 VT-SITE-01（过期许可反例）",
            round_id=C.ROUND_CB,
            rack_id=C.RACK_01,
            valid_from=C.dt(2026, 12, 3, 8, 0),
            valid_until=C.dt(2026, 12, 3, 8, 30),
            payload={"tool_id": C.CORE_TOOL["tool_id"], "nonce": "expired-demo",
                     "generated_on_site": True},
            note="有效期已过的工具许可，不能用于 09:05 的冷启动推导",
        )
    return Evidence(
        eid=C.CORE_TOOL["permit_eid"],
        kind=KIND_PERMIT,
        issuer=f"校验工具 {C.CORE_TOOL['tool_id']}（机房当场签发引导许可/工具照会）",
        round_id=C.ROUND_CB,
        rack_id=C.RACK_01,
        valid_from=C.T_CB_TOOL_GEN,
        valid_until=C.T_CB_TOOL_UNTIL,
        payload={"tool_id": C.CORE_TOOL["tool_id"], "nonce": C.CORE_TOOL["nonce"],
                 "generated_on_site": True, "explicit_validity": "30 分钟"},
        note="题目要求补进现场证据的工具照会；带明确有效期",
    )


def out3_evidence() -> list[Evidence]:
    pad = Evidence(
        eid=C.OUT3_EVIDENCE["pad_eid"],
        kind=KIND_PAD,
        issuer="独立安全垫确认台（新停电轮次上架前复验）",
        round_id=C.ROUND_OUT3,
        rack_id=C.RACK_01,
        valid_from=C.T_OUT3_PAD_REVERIFY,
        valid_until=C.T_OUT3_PAD_UNTIL,
        payload={"pad_id": C.OUT3_EVIDENCE["pad_id"], "confirm_id": C.OUT3_EVIDENCE["pad_confirm_id"],
                 "reverified_after_outage": True},
        note="独立已确认安全垫，且在本轮新停电后重新复验",
    )
    permit = Evidence(
        eid=C.OUT3_EVIDENCE["permit_eid"],
        kind=KIND_PERMIT,
        issuer=f"机房校验工具 {C.OUT3_EVIDENCE['tool_id']}（当场生成引导许可）",
        round_id=C.ROUND_OUT3,
        rack_id=C.RACK_01,
        valid_from=C.T_OUT3_TOOL_GEN,
        valid_until=C.T_OUT3_TOOL_UNTIL,
        payload={"tool_id": C.OUT3_EVIDENCE["tool_id"], "nonce": C.OUT3_EVIDENCE["nonce"],
                 "generated_on_site": True, "explicit_validity": "30 分钟"},
        note="新停电轮次现场生成、有效期明确的工具引导许可",
    )
    return [pad, permit]


# ---- 场景 1：核心甲/乙冷启动 -------------------------------------------------

def run_core(book: dict[str, Any]) -> dict[str, Any]:
    comps = [
        build_component("JIA", C.CORE_POLICY_SPEC["JIA"], 0, verify_seconds=120),
        build_component("YI", C.CORE_POLICY_SPEC["YI"], 1, verify_seconds=90),
    ]
    rejected = desk.prior_report_evidences(book, C.ROUND_CB)
    tool_ev = core_tool_evidence()

    positive = derive_sequence(
        C.ROUND_CB, comps, [tool_ev] + rejected, C.T_CB_AS_OF,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="补入工具照会后签出的甲/乙可行启动次序",
    )
    no_tool = derive_sequence(
        C.ROUND_CB, comps, list(rejected), C.T_CB_AS_OF,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="反例：只有台账两份上次完成报告，无工具/独立依据",
    )
    expired = derive_sequence(
        C.ROUND_CB, comps, [core_tool_evidence(expired=True)] + rejected, C.T_CB_AS_OF,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="反例：工具许可已过有效期",
    )

    rack_main = build_rack(C.CB1_LAYOUT, C.RACK_LIC_01)
    gate_main = run_delivery_gate(
        rack=rack_main, crew=CREW, sequence=positive.sequence,
        order_id=C.CB1_LAYOUT["order_id"], tray_id=C.CB1_LAYOUT["tray_id"],
        round_id=C.ROUND_CB, now=C.T_CB_RELEASE,
    )

    rack_sole = build_rack(C.SOLE_LAYOUT, C.RACK_LIC_02)
    gate_sole = run_delivery_gate(
        rack=rack_sole, crew=CREW, sequence=positive.sequence,
        order_id=C.SOLE_LAYOUT["order_id"], tray_id=C.SOLE_LAYOUT["tray_id"],
        round_id=C.ROUND_CB_SOLE, now=C.T_SOLE_GATE,
    )

    return {
        "components": comps,
        "core_evidence": [tool_ev],
        "rejected": rejected,
        "positive": positive,
        "no_tool": no_tool,
        "expired": expired,
        "rack_main": rack_main,
        "gate_main": gate_main,
        "rack_sole": rack_sole,
        "gate_sole": gate_sole,
    }


# ---- 场景 2：方案 A 固定校验垫 ----------------------------------------------

def schedule_fixed_bookings(bookings: list[dict[str, Any]], capacity: int) -> dict[str, Any]:
    accepted, deferred = [], []
    for b in bookings:
        if len(accepted) < capacity:
            accepted.append({**b, "status": "ACCEPTED", "capacity_seat": "CAP-SEAT-2"})
        else:
            deferred.append({**b, "status": "DEFERRED",
                             "reason": "PAD_PERMANENT_SEAT_REDUCED_FIXED_ORDER_CAPACITY_BY_ONE"})
    fulfilled = (
        len(accepted) == capacity
        and len(deferred) == len(bookings) - capacity
        and capacity == C.PLAN_A["effective_fixed_orders_with_pad"]
    )
    return {
        "contract_id": C.PLAN_A["capacity_contract_id"],
        "clause": C.PLAN_A["contract_clause"],
        "pad_permanent_seat": "CAP-SEAT-1",
        "original_seats": C.PLAN_A["original_seats"],
        "effective_capacity": capacity,
        "accepted": accepted,
        "deferred": deferred,
        "contract_fulfilled": fulfilled,
    }


def run_plan_a() -> dict[str, Any]:
    cids = ["REC-A1", "REC-A2", "REC-A3"]
    comps = [build_component(cid, C.PLAN_A["recovery_policy"][cid], i, 60)
             for i, cid in enumerate(cids)]
    pad = Evidence(
        eid=C.PLAN_A["pad_eid"], kind=KIND_PAD,
        issuer="独立校验垫确认台（固定上架 + 上架前复验）",
        round_id=C.ROUND_RST_A, rack_id=C.RACK_01,
        valid_from=C.T_PAD_REVERIFY_A, valid_until=C.T_PAD_REVERIFY_A + timedelta(hours=24),
        payload={"pad_id": C.PLAN_A["pad_id"], "confirm_id": C.PLAN_A["reverify_id"],
                 "mounted_seat": "CAP-SEAT-1", "pre_install_reverification": True},
        note="独立校验垫固定在机架并完成一次上架前复验",
    )
    result = derive_sequence(
        C.ROUND_RST_A, comps, [pad], C.T_PAD_REVERIFY_A,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="方案A：同批附件仅凭固定垫复验证据与照会链恢复，不等移动工具",
    )
    capacity = schedule_fixed_bookings(C.PLAN_A["bookings"], C.PLAN_A["effective_fixed_orders_with_pad"])
    rack = build_rack(C.PLAN_A_LAYOUT, C.RACK_LIC_01)
    gate = run_delivery_gate(
        rack=rack, crew=CREW, sequence=result.sequence,
        order_id=C.PLAN_A["recovery_order"], tray_id=C.PLAN_A["recovery_tray"],
        round_id=C.ROUND_RST_A, now=C.T_PLAN_A_RELEASE,
    )
    return {"components": comps, "pad": pad, "result": result, "capacity": capacity,
            "rack": rack, "gate": gate, "decision": "KEEP_FIXED_PAD"}


# ---- 场景 3：方案 B 空座保收入托盘 + 临时工具 -------------------------------

def run_plan_b() -> dict[str, Any]:
    cids = ["TB1", "TB2", "TB3"]
    comps = [build_component(cid, C.PLAN_B["recovery_policy"][cid], i, 60)
             for i, cid in enumerate(cids)]
    early = derive_sequence(
        C.ROUND_RST_B, comps, [], C.T_B_DISPATCH,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="方案B 到场前：机房无校验垫、临时工具未到，无任何本轮根证据",
    )
    mid = derive_sequence(
        C.ROUND_RST_B, comps, [], C.dt(2026, 12, 3, 10, 25),
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="方案B 派发后途中：仍无有效许可，恢复继续阻塞",
    )
    waiting_orders = [
        {"order_id": o["order_id"], "tray_id": o["tray_id"],
         "status": "WAITING_TOOL_ARRIVAL", "since": C.T_B_DISPATCH.isoformat(),
         "reason": f"临时校验工具 {C.PLAN_B['temp_tool_id']} 已派发但尚未真正到场，无法当场生成许可"}
        for o in C.PLAN_B["new_orders"]
    ]
    permit = Evidence(
        eid=C.PLAN_B["permit_eid"], kind=KIND_PERMIT,
        issuer=f"临时校验工具 {C.PLAN_B['temp_tool_id']}（到场后在机房当场生成）",
        round_id=C.ROUND_RST_B, rack_id=C.RACK_01,
        valid_from=C.T_B_PERMIT_GEN, valid_until=C.T_B_PERMIT_UNTIL,
        payload={"tool_id": C.PLAN_B["temp_tool_id"],
                 "dispatched_at": C.T_B_DISPATCH.isoformat(),
                 "arrived_at": C.T_B_ARRIVE.isoformat(),
                 "generated_on_site_after_arrival": True},
        note="工具真正到场后才生成；有效期明确",
    )
    late = derive_sequence(
        C.ROUND_RST_B, comps, [permit], C.T_B_PERMIT_GEN,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="方案B 工具到场并签发许可后，恢复次序成立",
    )
    rack = build_rack(C.PLAN_B_LAYOUT, C.RACK_LIC_01)
    gate1 = run_delivery_gate(
        rack=rack, crew=CREW, sequence=late.sequence,
        order_id=C.PLAN_B["new_orders"][0]["order_id"],
        tray_id=C.PLAN_B["new_orders"][0]["tray_id"],
        round_id=C.ROUND_RST_B, now=C.T_B_RELEASE,
    )
    gate2 = run_delivery_gate(
        rack=rack, crew=CREW, sequence=late.sequence,
        order_id=C.PLAN_B["new_orders"][1]["order_id"],
        tray_id=C.PLAN_B["new_orders"][1]["tray_id"],
        round_id=C.ROUND_RST_B, now=C.T_B_RELEASE + timedelta(minutes=5),
    )
    revenue_seat = rack.capacity_seats[C.PLAN_B["revenue_seat"]]
    revenue_booking = {
        "order_id": C.PLAN_B["revenue_order_id"],
        "tray_id": C.PLAN_B["revenue_tray"],
        "customer": C.PLAN_B["revenue_customer"],
        "paid": True,
        "reserved_seat": C.PLAN_B["revenue_seat"],
        "seat_state_after_restart": revenue_seat.occupant_kind,
        "seat_occupant": revenue_seat.occupant_id,
        "preserved": revenue_seat.occupant_kind == "paid_revenue_tray"
        and revenue_seat.occupant_id == C.PLAN_B["revenue_tray"],
    }
    contract_fulfilled = (
        early.feasible is False and mid.feasible is False
        and late.feasible and gate1.decision == "RELEASE" and gate2.decision == "RELEASE"
        and permit.valid_from >= C.T_B_ARRIVE and revenue_booking["preserved"]
    )
    return {"components": comps, "early": early, "mid": mid, "late": late,
            "permit": permit, "waiting_orders": waiting_orders, "rack": rack,
            "gate1": gate1, "gate2": gate2, "revenue_booking": revenue_booking,
            "contract_fulfilled": contract_fulfilled, "decision": "B_EMPTY_SEAT_TOOL_DISPATCH"}


# ---- 场景 4：新停电轮次三附件最终真实释放 -----------------------------------

def run_final(book: dict[str, Any]) -> dict[str, Any]:
    cids = ["OUT-A", "OUT-B", "OUT-C"]
    verify_map = {"OUT-A": 90, "OUT-B": 120, "OUT-C": 60}
    comps = [build_component(cid, C.OUT3_POLICY_SPEC[cid], i, verify_map[cid])
             for i, cid in enumerate(cids)]
    evidence = out3_evidence()
    rejected = desk.prior_report_evidences(book, C.ROUND_OUT3)
    result = derive_sequence(
        C.ROUND_OUT3, comps, evidence + rejected, C.T_OUT3_AS_OF,
        signer=C.VERIFIER, rack_id=C.RACK_01,
        sequence_note="现场切换：三个附件、三类不同任一启动条件、新停电轮次",
    )
    rack = build_rack(C.OUT3_LAYOUT, C.RACK_LIC_01)
    gate = run_delivery_gate(
        rack=rack, crew=CREW, sequence=result.sequence,
        order_id=C.OUT3_LAYOUT["order_id"], tray_id=C.OUT3_LAYOUT["tray_id"],
        round_id=C.ROUND_OUT3, now=C.T_OUT3_RELEASE,
    )
    return {"components": comps, "evidence": evidence, "rejected": rejected,
            "result": result, "rack": rack, "gate": gate}


# ---- 装机清单 / 审计 / 检查清单 ---------------------------------------------

def build_inventory(receipt: dict[str, dict[str, Any]],
                    core: dict[str, Any], plan_a: dict[str, Any],
                    plan_b: dict[str, Any], final: dict[str, Any]) -> dict[str, Any]:
    def entry(comp: Component) -> dict[str, Any]:
        rc = receipt.get(comp.cid, {})
        return {
            "cid": comp.cid,
            "display_name": comp.name,
            "manifest_index": comp.manifest_index,
            "receipt": {
                "name": comp.receipt_name,
                "version": comp.receipt_version,
                "supplier": comp.supplier,
                "build_digest": comp.receipt_digest,
                "installed_simulated_device": comp.device,
                "rack_id": comp.rack_id,
                "desk_installed_services": rc.get("installed_services", [comp.device]),
                "desk_reports": rc.get("reports", []),
            },
            "startup_condition_alternatives_OR": [c.to_dict() for c in comp.policy],
            "registered_code_ref": comp.code_ref,
            "registered_code_executed": False,
            "self_check_claim": comp.self_check_claim,
            "claim_is_not_evidence": True,
        }

    groups = [
        ("primary_cold_boot", C.ROUND_CB, C.RACK_01, core["components"], core["positive"]),
        ("fault_restart_plan_a", C.ROUND_RST_A, C.RACK_01, plan_a["components"], plan_a["result"]),
        ("fault_restart_plan_b_counterfactual", C.ROUND_RST_B, C.RACK_01, plan_b["components"], plan_b["late"]),
        ("final_outage_three_attachments", C.ROUND_OUT3, C.RACK_01, final["components"], final["result"]),
    ]
    manifests = {}
    total = 0
    for key, round_id, rack_id, comps, result in groups:
        manifests[key] = {
            "round_id": round_id,
            "rack_id": rack_id,
            "sequence_id": result.sequence.seq_id if result.sequence else None,
            "feasible_order": result.order_cids(),
            "entries": [entry(c) for c in comps],
        }
        total += len(comps)
    return {
        "manifest_id": "INV-COLDBOOT-20261203",
        "title": "验件人提交的装机清单（含版本供货溯源、装机模拟设备与启动条件）",
        "submitted_by": C.VERIFIER,
        "submitted_at": C.T_CB_SIGN.isoformat(),
        "receipt_desk": "package_desk.py -> packages.json（依赖回执台）",
        "global_rules": [
            "供应方“前次运行正常”等历史完成报告只入台账审计，不作为本轮冷启动核验",
            "箱面/装箱单“已自检”是主张，不是当前轮次的上电见证",
            "不执行任何被登记的组件代码；核验由声明式推导器完成",
            "每个启动条件为 OR 备选；命中证据必须属于当前轮次且在有效期内",
        ],
        "total_registered_attachments": total,
        "manifests": manifests,
    }


def assemble_audit(core, plan_a, plan_b, final) -> dict[str, Any]:
    traces: dict[str, Any] = {}
    traces[C.ROUND_CB] = build_component_traces(C.ROUND_CB, core["positive"], core["core_evidence"])
    traces[C.ROUND_RST_A] = build_component_traces(C.ROUND_RST_A, plan_a["result"], [plan_a["pad"]])
    traces[C.ROUND_RST_B] = build_component_traces(C.ROUND_RST_B, plan_b["late"], [plan_b["permit"]])
    traces[C.ROUND_OUT3] = build_component_traces(C.ROUND_OUT3, final["result"], final["evidence"])

    power_ledger, release_events, reservations = [], [], []
    for g in (core["gate_main"], core["gate_sole"], plan_a["gate"],
              plan_b["gate1"], plan_b["gate2"], final["gate"]):
        if g.power_event:
            power_ledger.append(g.power_event.to_dict())
        if g.release:
            release_events.append(g.release.to_dict())
        if g.reservation:
            reservations.append(g.reservation.to_dict())

    return {
        "component_traces": traces,
        "power_ledger": power_ledger,
        "release_events": release_events,
        "reservations": reservations,
        "fault_events": [
            {"event": "RACK_FAULT_RESTART", "rack_id": C.RACK_01, "at": C.T_FAULT.isoformat(),
             "note": "同一个试架故障重启；机房长期保管物品二选一（方案A/B 均已演练）"},
            {"event": "NEW_POWER_OUTAGE", "rack_id": C.RACK_01, "at": C.T_OUT3_OUTAGE.isoformat(),
             "restored_at": C.T_OUT3_RESTORE.isoformat(), "round_id": C.ROUND_OUT3},
        ],
    }


def build_checks(core, plan_a, plan_b, final) -> list[dict[str, Any]]:
    p, no_tool, expired = core["positive"], core["no_tool"], core["expired"]
    gm, gs = core["gate_main"], core["gate_sole"]
    a, b, f = plan_a, plan_b, final
    checks: list[dict[str, Any]] = []

    def add(cid: str, name: str, ok: bool, detail: str) -> None:
        checks.append({"id": cid, "name": name, "ok": bool(ok), "detail": detail})

    # 核心反例
    add("CB-01", "无工具/独立依据时冷启动不成立（甲↔乙互锁）",
        (not no_tool.feasible) and no_tool.cycle is not None and {"JIA", "YI"} <= set(no_tool.cycle or []),
        f"no_tool.feasible={no_tool.feasible}，策略环={no_tool.cycle}；阻塞："
        + "；".join(f"{x.cid}:{[r['reason'] for r in x.reasons]}" for x in no_tool.blocked))
    add("CB-02", "过期工具许可不能充当有效照会",
        not expired.feasible,
        f"expired.feasible={expired.feasible}（许可窗口 08:00~08:30，推导时刻 09:05）")
    add("CB-03", "两份上次完成报告被排除在本轮证据之外",
        len(core["rejected"]) >= 2 and all(not e.admitted for e in core["rejected"])
        and not any(w.consumed_eid.startswith("LEDGER-REPORT") for w in p.witnesses),
        f"台账历史/装机报告 {len(core['rejected'])} 条全部 admitted=False；正向次序未消费任何台账报告")

    # 核心正解
    add("CB-04", "补入工具照会后签出可行次序 乙→甲",
        p.feasible and p.order_cids() == ["YI", "JIA"] and p.cross_check_ok,
        f"order={p.order_cids()}；{p.note}")
    w_yi = next(w for w in p.witnesses if w.cid == "YI")
    w_jia = next(w for w in p.witnesses if w.cid == "JIA")
    add("CB-05", "乙从工具有效照会 PERMIT-CB1-7F3A 开始",
        w_yi.consumed_eid == C.CORE_TOOL["permit_eid"] and w_yi.consumed_kind == KIND_PERMIT
        and w_yi.started_at <= C.T_CB_TOOL_UNTIL,
        f"乙 seq={w_yi.seq} 消费 {w_yi.consumed_eid}（{w_yi.condition_label}），开始于 {w_yi.started_at.isoformat()}")
    add("CB-06", "甲从乙核验后发出的照会 AT-YI 开始且因果在先",
        w_jia.consumed_eid == f"AT-YI-{C.ROUND_CB}" and w_jia.consumed_kind == KIND_ATTEST
        and w_yi.seq < w_jia.seq,
        f"甲 seq={w_jia.seq} 消费 {w_jia.consumed_eid}；乙 seq={w_yi.seq} 在先")
    add("CB-07", "签名次序哈希可复核",
        p.sequence is not None and p.sequence.verify(),
        f"sequence={p.sequence.seq_id if p.sequence else None} signature={p.sequence.signature[:24] if p.sequence else None}…")

    # 交付：正常释放
    s1 = core["rack_main"].sockets["SOCK-1"]
    add("CB-08", "交付班组过许可证/签名/空插座/保护托盘四关后真实释放",
        gm.decision == "RELEASE" and gm.chosen_socket == "SOCK-2" and gm.release is not None
        and gm.power_event is not None and gm.power_event.powered is True,
        f"decision={gm.decision}，选座={gm.chosen_socket}，释放事件={gm.release.event_id if gm.release else None}，"
        f"上电={gm.power_event.powered if gm.power_event else None}")
    add("CB-09", "上一客户保护中的在用托盘未被触动",
        s1.tray_id == "TRAY-PREV-CUST09" and s1.protected and s1.in_use and not s1.occupied is False,
        f"SOCK-1 仍为 {s1.tray_id}（protected={s1.protected}, in_use={s1.in_use}）；新托盘落在 SOCK-2")

    # 单插座争用
    s0 = core["rack_sole"].sockets["SOCK-ONLY"]
    add("CB-10", "旧托盘占着唯一测试插座时新单只预约、不释放",
        gs.decision == "RESERVE" and gs.reservation is not None
        and len(core["rack_sole"].release_events) == 0
        and gs.power_event is not None and gs.power_event.powered is False
        and s0.tray_id == "TRAY-PREV-SOLE" and s0.occupied,
        f"decision={gs.decision}，预约={gs.reservation.reservation_id if gs.reservation else None}，"
        f"原因={gs.reservation.reason if gs.reservation else None}")
    add("CB-11", "预约使用的是同一份签出次序",
        gm.sequence_id == gs.sequence_id == p.sequence.seq_id,
        f"main={gm.sequence_id} sole={gs.sequence_id} signed={p.sequence.seq_id}")

    # 方案 A
    ra = a["result"]
    add("PA-01", "方案A：固定垫复验后无移动工具也能恢复 垫→REC-A1→A2→A3",
        ra.feasible and ra.order_cids() == ["REC-A1", "REC-A2", "REC-A3"]
        and all(w.consumed_kind != KIND_PERMIT for w in ra.witnesses)
        and ra.witnesses[0].consumed_eid == C.PLAN_A["pad_eid"],
        f"order={ra.order_cids()}；首件消费固定垫证据 {C.PLAN_A['pad_eid']}；全程无工具许可")
    add("PA-02", "方案A：垫长期占座，容量约定兑现为少接一家固定试单",
        a["capacity"]["contract_fulfilled"]
        and [x["order_id"] for x in a["capacity"]["accepted"]] == ["FIXED-ORDER-A1"]
        and [x["order_id"] for x in a["capacity"]["deferred"]] == ["FIXED-ORDER-A2"],
        f"有效容量={a['capacity']['effective_capacity']}；接受={[x['order_id'] for x in a['capacity']['accepted']]}，"
        f"顺延={[x['order_id'] for x in a['capacity']['deferred']]}")
    add("PA-03", "方案A：恢复批过闸并真实释放、当轮上电",
        a["gate"].decision == "RELEASE" and a["gate"].power_event and a["gate"].power_event.powered,
        f"decision={a['gate'].decision} socket={a['gate'].chosen_socket}")

    # 方案 B
    add("PB-01", "方案B：临时工具到场前恢复持续阻塞、新试单等待",
        (not b["early"].feasible) and (not b["mid"].feasible)
        and all(o["status"] == "WAITING_TOOL_ARRIVAL" for o in b["waiting_orders"]),
        f"early.feasible={b['early'].feasible}，mid.feasible={b['mid'].feasible}；等待单="
        + ",".join(o["order_id"] for o in b["waiting_orders"]))
    add("PB-02", "方案B：工具真正到场并当场签发有效许可后次序成立",
        b["late"].feasible and b["late"].order_cids() == ["TB1", "TB2", "TB3"]
        and b["late"].witnesses[0].consumed_eid == C.PLAN_B["permit_eid"]
        and b["permit"].valid_from >= C.T_B_ARRIVE,
        f"order={b['late'].order_cids()}；许可生成 {b['permit'].valid_from.isoformat()} >= 到场 {C.T_B_ARRIVE.isoformat()}")
    add("PB-03", "方案B：等待的两张新试单在到场后用同一次序释放",
        b["gate1"].decision == "RELEASE" and b["gate2"].decision == "RELEASE"
        and len(b["rack"].release_events) == 2
        and all(e.at >= C.T_B_ARRIVE for e in b["rack"].release_events),
        f"释放事件={[e.event_id for e in b['rack'].release_events]}；插座="
        f"{b['gate1'].chosen_socket},{b['gate2'].chosen_socket}")
    add("PB-04", "方案B：已获收入第二托盘的座被保留、未被垫占用",
        b["revenue_booking"]["preserved"],
        f"座位 {C.PLAN_B['revenue_seat']} 状态={b['revenue_booking']['seat_state_after_restart']}，"
        f"占用者={b['revenue_booking']['seat_occupant']}，收款订单={b['revenue_booking']['order_id']}")
    add("PB-05", "方案B 合同可独自兑现",
        b["contract_fulfilled"], "到场前等待、到场后恢复、收入托盘座位保留，全部成立")

    # 最终三附件
    rf = f["result"]
    kinds = [w.consumed_kind for w in rf.witnesses]
    eids = [w.consumed_eid for w in rf.witnesses]
    add("OUT-01", "新停电轮次三附件按不同任一条件导出次序 A→B→C",
        rf.feasible and rf.order_cids() == ["OUT-A", "OUT-B", "OUT-C"]
        and kinds == [KIND_PAD, KIND_ATTEST, KIND_PERMIT]
        and eids == [C.OUT3_EVIDENCE["pad_eid"], f"AT-OUT-A-{C.ROUND_OUT3}", C.OUT3_EVIDENCE["permit_eid"]]
        and rf.cross_check_ok and rf.sequence.verify(),
        f"order={rf.order_cids()}；依据种类={kinds}；依据={eids}")
    s1f = f["rack"].sockets["SOCK-1"]
    add("OUT-02", "最终轮次过闸：新托盘释放到 SOCK-3，保护旧托盘仍在 SOCK-1",
        f["gate"].decision == "RELEASE" and f["gate"].chosen_socket == "SOCK-3"
        and f["gate"].release is not None and f["gate"].power_event.powered is True
        and s1f.tray_id == "TRAY-PREV-CUST09" and s1f.protected and s1f.in_use,
        f"decision={f['gate'].decision} 选座={f['gate'].chosen_socket}；"
        f"SOCK-1={s1f.tray_id} 保护中；释放事件={f['gate'].release.event_id}")
    add("SYS-01", "全流程未执行任何被登记组件代码",
        all(r.code_executed is False for r in (p, no_tool, expired, a["result"], b["early"], b["mid"], b["late"], rf)),
        "所有 Component.code_ref 仅登记不调用；DerivationResult.code_executed=False")

    return checks


def run_full(root: Path | str | None = None) -> tuple[dict[str, Any], dict[str, Path]]:
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    book_path = root / "packages.json"
    book = desk.ensure_seeded(book_path)
    receipt = desk.receipt_index(book)

    core = run_core(book)
    plan_a = run_plan_a()
    plan_b = run_plan_b()
    final = run_final(book)

    checks = build_checks(core, plan_a, plan_b, final)
    audit = assemble_audit(core, plan_a, plan_b, final)
    inventory = build_inventory(receipt, core, plan_a, plan_b, final)

    bundle = {
        "title": "冷启动上电见证核验与模拟台架放行全流程结果",
        "question": "两套组件都写着已经自检，开箱后的冷启动能成立吗？",
        "answer_summary": (
            "仅凭箱面自检标注与台账两份“上次完成报告”不能成立：旧报告不可复用，且甲↔乙在证据层互锁。"
            "把校验工具当场签发、在有效期内的引导许可（工具照会）补入本轮现场证据后，"
            "可签出可行次序 乙(凭工具照会) → 甲(凭乙核验后照会)；交付班组凭该次序过许可证/空插座/保护托盘闸门，"
            "在 SIM-RACK-01/SOCK-2 真实释放新托盘。若唯一插座被上一客户保护托盘占用，则同一次序下新单只预约。"
            "故障重启的两种长期保管方案均独立演练兑现；最终新停电轮次以三个不同启动条件附件导出 "
            "OUT-A(安全垫)→OUT-B(附件一照会)→OUT-C(工具许可) 并在 SOCK-3 真实释放。"
        ),
        "all_checks_passed": all(c["ok"] for c in checks),
        "checks": checks,
        "receipt_index": receipt,
        "inventory": inventory,
        "audit": audit,
        "scenario_results": {
            "core": {
                "positive": core["positive"].to_dict(),
                "no_tool_negative": core["no_tool"].to_dict(),
                "expired_permit_negative": core["expired"].to_dict(),
                "delivery_release": core["gate_main"].to_dict(),
                "delivery_sole_socket_reservation": core["gate_sole"].to_dict(),
            },
            "plan_a_fixed_pad": {
                "decision": plan_a["decision"],
                "derivation": plan_a["result"].to_dict(),
                "capacity": plan_a["capacity"],
                "delivery": plan_a["gate"].to_dict(),
            },
            "plan_b_tool_dispatch": {
                "decision": plan_b["decision"],
                "early_blocked": plan_b["early"].to_dict(),
                "en_route_blocked": plan_b["mid"].to_dict(),
                "after_arrival": plan_b["late"].to_dict(),
                "waiting_orders": plan_b["waiting_orders"],
                "revenue_booking": plan_b["revenue_booking"],
                "contract_fulfilled": plan_b["contract_fulfilled"],
                "delivery_order_1": plan_b["gate1"].to_dict(),
                "delivery_order_2": plan_b["gate2"].to_dict(),
            },
            "final_outage_three_attachments": {
                "derivation": final["result"].to_dict(),
                "delivery": final["gate"].to_dict(),
            },
        },
    }

    from .report import write_outputs
    paths = write_outputs(root, bundle)
    return bundle, paths
