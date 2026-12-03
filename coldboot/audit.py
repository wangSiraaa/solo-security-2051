"""审计回查：哪件组件从哪张有效照会开始；哪台试架当轮是否上电。"""
from __future__ import annotations

from typing import Any, Optional

from .model import DerivationResult, Evidence


def build_component_traces(
    round_id: str,
    result: DerivationResult,
    initial_evidence: list[Evidence],
) -> dict[str, dict[str, Any]]:
    """把一次推导结果整理成“组件 → 起始依据”的可回查记录。"""
    info: dict[str, dict[str, Any]] = {}
    ev_by_id = {e.eid: e for e in initial_evidence}
    for w in result.witnesses:
        ev = ev_by_id.get(w.consumed_eid)
        if ev is None and w.consumed_kind == "component_attestation":
            # 下游消费的是本轮更早见证发出的照会，用发出该照会的见证补全来源
            src_w = next((x for x in result.witnesses if x.attestation_eid == w.consumed_eid), None)
            issuer = f"{src_w.cid} 核验完成照会" if src_w else "本轮组件照会"
            window = f"{src_w.verified_at.isoformat()} 起 8 小时" if src_w else "本轮有效"
            source_cid = src_w.cid if src_w else None
        else:
            issuer = ev.issuer if ev else "未知证据"
            window = ev.window_text() if ev else "—"
            source_cid = ev.payload.get("from_component") if ev else None
            if w.consumed_kind == "independent_safety_pad":
                source_cid = ev.payload.get("pad_id") if ev else None
            if w.consumed_kind == "tool_bootstrap_permit":
                source_cid = ev.payload.get("tool_id") if ev else None
        info[w.cid] = {
            "round_id": round_id,
            "seq": w.seq,
            "cid": w.cid,
            "started_at": w.started_at.isoformat(),
            "verified_at": w.verified_at.isoformat(),
            "started_from_evidence_id": w.consumed_eid,
            "evidence_kind": w.consumed_kind,
            "evidence_issuer": issuer,
            "evidence_valid_window": window,
            "evidence_source_ref": source_cid,
            "chosen_condition": w.condition_label,
            "emitted_attestation_id": w.attestation_eid,
            "causal_predecessor_cid": source_cid if w.consumed_kind == "component_attestation" else None,
            "registered_code_executed": False,
        }
    return info


def query_component_trace(audit: dict[str, Any], round_id: str, cid: str) -> Optional[dict[str, Any]]:
    return audit.get("component_traces", {}).get(round_id, {}).get(cid)


def query_rack_power(audit: dict[str, Any], rack_id: str, round_id: Optional[str] = None) -> list[dict[str, Any]]:
    out = []
    for ev in audit.get("power_ledger", []):
        if ev["rack_id"] != rack_id:
            continue
        if round_id and ev["round_id"] != round_id:
            continue
        out.append(ev)
    return out
