"""冷启动可行次序推导器。

规则：
* 只承认本轮现场证据（当前已知初始证据）与推导过程中由“已核验组件”发出的照会；
* 回执台账里的历史完成报告以 ``admitted=False`` 进入审计，永不参与推导；
* 每个组件按供货说明中备选条件的书写顺序取第一个在当前逻辑时刻可满足的条件；
* 每一步在“装机清单顺序”中选取当前可启动的最靠前组件，得到确定性的实际次序；
* 找不到任何可启动组件时给出阻塞原因与策略层依赖环（甲/乙互锁的诊断）；
* 全程只做声明式核验，不执行任何组件登记代码。
"""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from .model import (
    KIND_PAD,
    KIND_ATTEST,
    KIND_PERMIT,
    Evidence,
    SignedSequence,
    SequenceEntry,
    Witness,
    BlockedComponent,
    StepTrace,
    DerivationResult,
    Component,
)

ATTESTATION_TTL = timedelta(hours=8)
STEP_GAP = timedelta(seconds=20)
SIGNER_DEFAULT = "验件人/VERIFIER-01"


def detect_policy_cycle(components: list[Component]) -> Optional[list[str]]:
    """在“照会依赖”边上寻找环，返回一条环路径（如 ['JIA', 'YI', 'JIA']）。"""
    cids = {c.cid for c in components}
    graph: dict[str, list[str]] = {c.cid: [] for c in components}
    for c in components:
        for cond in c.policy:
            if cond.kind == KIND_ATTEST and cond.ref in cids and cond.ref not in graph[c.cid]:
                graph[c.cid].append(cond.ref)

    color: dict[str, int] = {cid: 0 for cid in cids}  # 0 白 1 灰 2 黑
    stack: list[str] = []

    def dfs(node: str) -> Optional[list[str]]:
        color[node] = 1
        stack.append(node)
        for nxt in graph[node]:
            if color[nxt] == 1:
                # 找到回边：从栈中 nxt 的位置截到末尾，再补上 nxt
                start = stack.index(nxt)
                return stack[start:] + [nxt]
            if color[nxt] == 0:
                found = dfs(nxt)
                if found:
                    return found
        stack.pop()
        color[node] = 2
        return None

    for cid in sorted(cids):
        if color[cid] == 0:
            found = dfs(cid)
            if found:
                return found
    return None


def _evaluate_component(
    comp: Component, evidences: list[Evidence], now
) -> tuple[Optional[int], Optional[Evidence], list[dict]]:
    """按备选书写顺序评估，返回 (选中条件下标, 命中证据, 逐条评估 trace)。"""
    evaluations: list[dict] = []
    for idx, cond in enumerate(comp.policy):
        ev = cond.match(evidences, now)
        if ev is not None:
            evaluations.append(
                {
                    "condition_index": idx,
                    "kind": cond.kind,
                    "ref": cond.ref,
                    "label": cond.label,
                    "satisfied": True,
                    "evidence_id": ev.eid,
                    "evidence_window": ev.window_text(),
                }
            )
            return idx, ev, evaluations
        # 记录未命中原因，便于验件审计
        existing = [
            e
            for e in evidences
            if e.kind == cond.kind
            and (
                (cond.kind == KIND_PAD and e.payload.get("pad_id") == cond.ref)
                or (cond.kind == KIND_ATTEST and e.payload.get("from_component") == cond.ref)
                or (cond.kind == KIND_PERMIT and e.payload.get("tool_id") == cond.ref)
            )
        ]
        if existing:
            e0 = existing[0]
            reason = "证据存在但在当前时刻不在有效期内" if not e0.valid_at(now) else "证据已被标记为不可用"
            evidence_id = e0.eid
            window = e0.window_text()
        else:
            reason = "现场证据中没有对应依据"
            evidence_id = None
            window = None
        evaluations.append(
            {
                "condition_index": idx,
                "kind": cond.kind,
                "ref": cond.ref,
                "label": cond.label,
                "satisfied": False,
                "reason": reason,
                "evidence_id": evidence_id,
                "evidence_window": window,
            }
        )
    return None, None, evaluations


def derive_sequence(
    round_id: str,
    components: list[Component],
    initial_evidence: list[Evidence],
    as_of,
    signer: str = SIGNER_DEFAULT,
    rack_id: Optional[str] = None,
    sequence_note: str = "",
) -> DerivationResult:
    """从当前确知证据出发，按实际顺序导出上电见证与签名次序。"""
    rack_id = rack_id or (components[0].rack_id if components else "UNKNOWN")
    # 装机清单顺序即确定性的同波次选择优先级
    ordered = sorted(components, key=lambda c: c.manifest_index)
    by_id = {c.cid: c for c in components}

    available: list[Evidence] = [e for e in initial_evidence if e.admitted]
    rejected = [e for e in initial_evidence if not e.admitted]
    admitted_ids = [e.eid for e in available]

    witnesses: list[Witness] = []
    steps: list[StepTrace] = []
    pending = list(ordered)
    clock = as_of
    seq_no = 0

    while pending:
        chosen: Optional[tuple[Component, int, Evidence, list[dict]]] = None
        # 每一轮扫描都按装机清单顺序；跳过当前不可启动的组件
        for comp in pending:
            idx, ev, evals = _evaluate_component(comp, available, clock)
            if idx is not None and ev is not None:
                chosen = (comp, idx, ev, evals)
                break
        if chosen is None:
            break
        comp, cond_idx, consumed, evaluations = chosen
        seq_no += 1
        started_at = clock
        verified_at = started_at + timedelta(seconds=comp.verify_seconds)
        attestation_eid = f"AT-{comp.cid}-{round_id}"
        witness = Witness(
            seq=seq_no,
            round_id=round_id,
            cid=comp.cid,
            started_at=started_at,
            verified_at=verified_at,
            condition_index=cond_idx,
            condition_label=comp.policy[cond_idx].label,
            consumed_eid=consumed.eid,
            consumed_kind=consumed.kind,
            attestation_eid=attestation_eid,
            verify_seconds=comp.verify_seconds,
        )
        witnesses.append(witness)
        steps.append(
            StepTrace(
                step=seq_no,
                cid=comp.cid,
                clock_before=started_at,
                clock_after=verified_at + STEP_GAP,
                chosen_condition_index=cond_idx,
                chosen_condition_label=comp.policy[cond_idx].label,
                consumed_eid=consumed.eid,
                evaluations=evaluations,
            )
        )
        # 核验成功后才发出本轮照会（严格晚于见证时间）
        att = Evidence(
            eid=attestation_eid,
            kind=KIND_ATTEST,
            issuer=f"{comp.cid} 核验完成照会",
            round_id=round_id,
            valid_from=verified_at,
            valid_until=verified_at + ATTESTATION_TTL,
            payload={
                "from_component": comp.cid,
                "witness_seq": seq_no,
                "witness_id": f"W-{round_id}-{seq_no:02d}-{comp.cid}",
            },
            note="组件成功核验后才发出的照会",
        )
        available.append(att)
        admitted_ids.append(att.eid)
        pending.remove(comp)
        clock = verified_at + STEP_GAP

    feasible = not pending and len(witnesses) == len(components)

    blocked: list[BlockedComponent] = []
    if pending:
        for comp in pending:
            reasons = []
            # 时钟停在最后一步之后，重新评估以拿到完整的未满足原因
            _, _, evaluations = _evaluate_component(comp, available, clock)
            for e in evaluations:
                if not e["satisfied"]:
                    reasons.append(
                        {
                            "condition_index": e["condition_index"],
                            "kind": e["kind"],
                            "ref": e["ref"],
                            "label": e["label"],
                            "reason": e["reason"],
                            "evidence_id": e.get("evidence_id"),
                        }
                    )
            blocked.append(BlockedComponent(cid=comp.cid, label=comp.label, reasons=reasons))

    cycle = detect_policy_cycle(components) if not feasible else None

    sequence: Optional[SignedSequence] = None
    cross_ok = False
    if feasible:
        entries = [
            SequenceEntry(
                seq=w.seq,
                cid=w.cid,
                consumed_eid=w.consumed_eid,
                consumed_kind=w.consumed_kind,
                attestation_eid=w.attestation_eid,
            )
            for w in witnesses
        ]
        signed_at = clock
        seq_id = f"SEQ-{round_id}-{len(witnesses):02d}"
        sequence = SignedSequence(
            seq_id=seq_id,
            signer=signer,
            signed_at=signed_at,
            round_id=round_id,
            rack_id=rack_id,
            entries=entries,
            signature="",
            note=sequence_note or "验件人依据本轮当前证据签出的可行启动次序",
        )
        sequence.signature = sequence.recompute_signature()
        cross_ok = _cross_check(witnesses, components, initial_evidence + [e for e in available if e.kind == KIND_ATTEST])
        if not cross_ok:
            feasible = False
            sequence = None

    note = ""
    if feasible:
        note = f"已按实际顺序导出 {len(witnesses)} 条上电见证，签名次序 {sequence.seq_id} 可交付班组过闸。"
    else:
        if cycle:
            note = f"推导停滞：策略依赖存在环 {' → '.join(cycle)}；当前证据无法打破互锁，冷启动不成立。"
        else:
            note = "推导停滞：存在组件的全部备选条件均无本轮有效证据，冷启动不成立。"

    return DerivationResult(
        round_id=round_id,
        feasible=feasible,
        witnesses=witnesses,
        sequence=sequence,
        steps=steps,
        blocked=blocked,
        cycle=cycle,
        admitted_evidence_ids=admitted_ids,
        rejected_evidence=rejected,
        cross_check_ok=cross_ok,
        code_executed=False,
        note=note,
    )


def _cross_check(
    witnesses: list[Witness],
    components: list[Component],
    all_evidence: list[Evidence],
) -> bool:
    """独立复核：每条见证引用的证据真实、有效、类型/指向正确，照会因果在前。"""
    by_id = {e.eid: e for e in all_evidence}
    comp_by_id = {c.cid: c for c in components}
    seen_cids: set[str] = set()
    for w in witnesses:
        if w.cid in seen_cids:
            return False
        seen_cids.add(w.cid)
        comp = comp_by_id.get(w.cid)
        if comp is None or w.condition_index >= len(comp.policy):
            return False
        cond = comp.policy[w.condition_index]
        ev = by_id.get(w.consumed_eid)
        if ev is None or ev.kind != cond.kind or not ev.admitted:
            return False
        if not ev.valid_at(w.started_at):
            return False
        if cond.kind == KIND_ATTEST:
            src = ev.payload.get("from_component")
            if src != cond.ref:
                return False
            src_witness = next((x for x in witnesses if x.cid == src), None)
            if src_witness is None or src_witness.seq >= w.seq:
                return False  # 被依赖组件必须在更早的步骤完成核验
            if ev.valid_from is None or ev.valid_from > w.started_at:
                return False  # 照会必须在源见证之后才发出
        elif cond.kind == "independent_safety_pad":
            if ev.payload.get("pad_id") != cond.ref:
                return False
        elif cond.kind == "tool_bootstrap_permit":
            if ev.payload.get("tool_id") != cond.ref:
                return False
    return len(seen_cids) == len(components)
