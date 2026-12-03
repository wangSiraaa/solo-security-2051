"""冷启动上电见证核验的领域模型。

所有组件都是**声明式策略**：供货说明里列出的启动条件（备选 OR 组）只是数据，
本模块不会导入、调用或执行任何被登记的组件代码。
"""
from __future__ import annotations

import dataclasses
import hashlib
import itertools
from datetime import datetime
from typing import Any, Optional

# ---- 证据 / 条件类型（题目给出的三类可依赖依据） -----------------------------

KIND_PAD = "independent_safety_pad"
"""独立已确认的安全垫（含上架前/本轮复验记录）。"""

KIND_ATTEST = "component_attestation"
"""别的组件成功核验后才发出的照会。"""

KIND_PERMIT = "tool_bootstrap_permit"
"""带明确有效期、由校验工具在机房当场生成的引导许可（工具照会）。"""

KIND_PRIOR = "supplier_prior_run_report"
"""供应方报来的“前次运行正常”等历史完成报告——不得作为本轮冷启动证据。"""

ADMITTED_KINDS = (KIND_PAD, KIND_ATTEST, KIND_PERMIT)


def parse_ts(value: str | datetime | None) -> Optional[datetime]:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


@dataclasses.dataclass
class Evidence:
    """一条现场证据 / 照会 / 许可。"""

    eid: str
    kind: str
    issuer: str
    round_id: str
    rack_id: Optional[str] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    payload: dict[str, Any] = dataclasses.field(default_factory=dict)
    admitted: bool = True
    note: str = ""

    def valid_at(self, when: datetime) -> bool:
        """该证据在 ``when`` 时刻是否为“当前轮次、当前有效”的可用证据。"""
        if not self.admitted:
            return False
        if self.valid_from is not None and when < self.valid_from:
            return False
        if self.valid_until is not None and when > self.valid_until:
            return False
        return True

    def window_text(self) -> str:
        fmt = "%Y-%m-%d %H:%M:%S%z"
        a = self.valid_from.strftime(fmt) if self.valid_from else "—"
        b = self.valid_until.strftime(fmt) if self.valid_until else "长期/未注明"
        return f"{a} ~ {b}"

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["valid_from"] = self.valid_from.isoformat() if self.valid_from else None
        d["valid_until"] = self.valid_until.isoformat() if self.valid_until else None
        return d


@dataclasses.dataclass
class Condition:
    """供货说明中的一组备选启动条件之一。

    ``kind`` 取 ``KIND_PAD / KIND_ATTEST / KIND_PERMIT``；
    ``ref`` 分别为安全垫编号、被依赖组件 cid、校验工具编号。
    """

    kind: str
    ref: str
    label: str

    def match(self, evidences: list[Evidence], when: datetime) -> Optional[Evidence]:
        for ev in evidences:
            if ev.kind != self.kind or not ev.admitted:
                continue
            if self.kind == KIND_PAD and ev.payload.get("pad_id") != self.ref:
                continue
            if self.kind == KIND_ATTEST and ev.payload.get("from_component") != self.ref:
                continue
            if self.kind == KIND_PERMIT and ev.payload.get("tool_id") != self.ref:
                continue
            if ev.valid_at(when):
                return ev
        return None

    def describe(self) -> str:
        return f"[{self.kind}] {self.label}（ref={self.ref}）"

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Component:
    """一件展陈保护附件 / 一套组件的声明式装机描述。"""

    cid: str
    name: str
    manifest_index: int
    receipt_name: str
    receipt_version: str
    receipt_digest: str
    supplier: str
    device: str
    rack_id: str
    label: str
    policy: list[Condition]
    verify_seconds: int = 90
    code_ref: Optional[str] = None
    """登记的组件代码引用；核验引擎只记录、绝不执行。"""
    self_check_claim: str = ""
    """箱面/供应方“已自检”标注——主张，不是本轮见证。"""

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["policy"] = [c.to_dict() for c in self.policy]
        return d


@dataclasses.dataclass
class Witness:
    """一次按实际顺序导出的上电见证。"""

    seq: int
    round_id: str
    cid: str
    started_at: datetime
    verified_at: datetime
    condition_index: int
    condition_label: str
    consumed_eid: str
    consumed_kind: str
    attestation_eid: str
    verify_seconds: int
    status: str = "power_on_verified"
    derivation: str = "coldboot.planner.declarative"
    registered_code_executed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "round_id": self.round_id,
            "cid": self.cid,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "verified_at": self.verified_at.isoformat(),
            "verify_seconds": self.verify_seconds,
            "condition_index": self.condition_index,
            "condition_label": self.condition_label,
            "consumed_evidence_id": self.consumed_eid,
            "consumed_evidence_kind": self.consumed_kind,
            "emitted_attestation_id": self.attestation_eid,
            "derivation": self.derivation,
            "registered_code_executed": self.registered_code_executed,
        }


@dataclasses.dataclass
class SequenceEntry:
    seq: int
    cid: str
    consumed_eid: str
    consumed_kind: str
    attestation_eid: str


@dataclasses.dataclass
class SignedSequence:
    """验件人签出的可行启动次序（含规范哈希签名）。"""

    seq_id: str
    signer: str
    signed_at: datetime
    round_id: str
    rack_id: str
    entries: list[SequenceEntry]
    signature: str
    algorithm: str = "sha256-canonical-v1"
    verdict: str = "FEASIBLE"
    note: str = ""

    def canonical_payload(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "round_id": self.round_id,
            "rack_id": self.rack_id,
            "signer": self.signer,
            "signed_at": self.signed_at.isoformat(),
            "order": [
                {
                    "seq": e.seq,
                    "cid": e.cid,
                    "consumed_eid": e.consumed_eid,
                    "consumed_kind": e.consumed_kind,
                    "attestation_eid": e.attestation_eid,
                }
                for e in self.entries
            ],
        }

    def recompute_signature(self) -> str:
        import json

        raw = json.dumps(self.canonical_payload(), ensure_ascii=False, sort_keys=True).encode("utf-8")
        return "sha256:" + hashlib.sha256(raw).hexdigest()

    def verify(self) -> bool:
        return self.signature == self.recompute_signature()

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["signed_at"] = self.signed_at.isoformat()
        d["entries"] = [dataclasses.asdict(e) for e in self.entries]
        d["signature_valid"] = self.verify()
        return d


@dataclasses.dataclass
class BlockedComponent:
    cid: str
    label: str
    reasons: list[dict[str, Any]]


@dataclasses.dataclass
class StepTrace:
    step: int
    cid: str
    clock_before: datetime
    clock_after: datetime
    chosen_condition_index: Optional[int]
    chosen_condition_label: Optional[str]
    consumed_eid: Optional[str]
    evaluations: list[dict[str, Any]]


@dataclasses.dataclass
class DerivationResult:
    round_id: str
    feasible: bool
    witnesses: list[Witness]
    sequence: Optional[SignedSequence]
    steps: list[StepTrace]
    blocked: list[BlockedComponent]
    cycle: Optional[list[str]]
    admitted_evidence_ids: list[str]
    rejected_evidence: list[Evidence]
    cross_check_ok: bool
    code_executed: bool = False
    note: str = ""

    def order_cids(self) -> list[str]:
        return [w.cid for w in self.witnesses]

    def to_dict(self) -> dict[str, Any]:
        return {
            "round_id": self.round_id,
            "feasible": self.feasible,
            "order_cids": self.order_cids(),
            "cross_check_ok": self.cross_check_ok,
            "code_executed": self.code_executed,
            "note": self.note,
            "witnesses": [w.to_dict() for w in self.witnesses],
            "sequence": self.sequence.to_dict() if self.sequence else None,
            "steps": [dataclasses.asdict(s) for s in self.steps],
            "blocked": [dataclasses.asdict(b) for b in self.blocked],
            "policy_cycle": self.cycle,
            "admitted_evidence_ids": self.admitted_evidence_ids,
            "rejected_evidence": [e.to_dict() for e in self.rejected_evidence],
        }


# ---- 交付 / 台架模拟模型 -------------------------------------------------------


@dataclasses.dataclass
class RackLicense:
    rack_id: str
    license_id: str
    valid_from: datetime
    valid_until: datetime

    def valid_at(self, when: datetime) -> bool:
        return self.valid_from <= when <= self.valid_until


@dataclasses.dataclass
class CrewLicense:
    crew_id: str
    name: str
    license_id: str
    valid_from: datetime
    valid_until: datetime
    authorized_racks: list[str]

    def valid_at(self, when: datetime, rack_id: str) -> bool:
        return (
            self.valid_from <= when <= self.valid_until
            and rack_id in self.authorized_racks
        )


@dataclasses.dataclass
class SocketState:
    socket_id: str
    occupied: bool = False
    tray_id: Optional[str] = None
    customer: Optional[str] = None
    protected: bool = False
    in_use: bool = False
    note: str = ""


@dataclasses.dataclass
class CapacitySeat:
    seat_id: str
    occupant_kind: str = "free"  # free / fixed_pad / paid_revenue_tray / fixed_order
    occupant_id: Optional[str] = None
    note: str = ""


@dataclasses.dataclass
class ReleaseEvent:
    event_id: str
    round_id: str
    rack_id: str
    socket_id: str
    tray_id: str
    order_id: str
    sequence_id: str
    at: datetime
    simulated: bool = True
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["at"] = self.at.isoformat()
        return d


@dataclasses.dataclass
class RackPowerEvent:
    event_id: str
    rack_id: str
    round_id: str
    powered: bool
    at: datetime
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["at"] = self.at.isoformat()
        return d


@dataclasses.dataclass
class Reservation:
    reservation_id: str
    order_id: str
    round_id: str
    rack_id: str
    sequence_id: str
    reason: str
    waiting_for: str
    created_at: datetime
    status: str = "WAITING_SOCKET"

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["created_at"] = self.created_at.isoformat()
        return d


@dataclasses.dataclass
class GateCheck:
    name: str
    passed: bool
    detail: str


@dataclasses.dataclass
class GateReport:
    round_id: str
    rack_id: str
    order_id: str
    tray_id: str
    sequence_id: str
    at: datetime
    checks: list[GateCheck]
    decision: str  # RELEASE / RESERVE / DENY
    chosen_socket: Optional[str] = None
    release: Optional[ReleaseEvent] = None
    reservation: Optional[Reservation] = None
    power_event: Optional[RackPowerEvent] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "round_id": self.round_id,
            "rack_id": self.rack_id,
            "order_id": self.order_id,
            "tray_id": self.tray_id,
            "sequence_id": self.sequence_id,
            "at": self.at.isoformat(),
            "decision": self.decision,
            "chosen_socket": self.chosen_socket,
            "checks": [dataclasses.asdict(c) for c in self.checks],
            "release": self.release.to_dict() if self.release else None,
            "reservation": self.reservation.to_dict() if self.reservation else None,
            "power_event": self.power_event.to_dict() if self.power_event else None,
        }


class SimulatedRack:
    """模拟试验架：插座状态、容量座、释放与上电事件的内存世界。"""

    _event_counter = itertools.count(1)

    def __init__(
        self,
        rack_id: str,
        rack_license: RackLicense,
        sockets: list[SocketState],
        capacity_seats: Optional[list[CapacitySeat]] = None,
    ):
        self.rack_id = rack_id
        self.rack_license = rack_license
        self.sockets = {s.socket_id: s for s in sockets}
        self.capacity_seats = {s.seat_id: s for s in (capacity_seats or [])}
        self.release_events: list[ReleaseEvent] = []
        self.power_events: list[RackPowerEvent] = []

    def free_sockets(self) -> list[SocketState]:
        return [s for s in self.sockets.values() if not s.occupied]

    def protected_trays(self) -> list[SocketState]:
        return [s for s in self.sockets.values() if s.occupied and s.protected]

    def next_event_id(self, prefix: str) -> str:
        return f"{prefix}-{self.rack_id}-{next(self._event_counter):04d}"

    def record_power(self, round_id: str, powered: bool, at: datetime, reason: str) -> RackPowerEvent:
        ev = RackPowerEvent(
            event_id=self.next_event_id("PWR"),
            rack_id=self.rack_id,
            round_id=round_id,
            powered=powered,
            at=at,
            reason=reason,
        )
        self.power_events.append(ev)
        return ev
