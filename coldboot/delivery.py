"""交付班组过闸与模拟台架释放。

闸门顺序对应题目要求：
1. 班组台架许可证（人员/执照 + 台架执照 + 有效期 + 授权台架）；
2. 验件人签出的可行次序（签名哈希复核 + FEASIBLE）；
3. 存在空测试插座；
4. 上一客户要保护的“正在用托盘”位置明确且不被选中、不被触动。

全部通过才在**模拟台架**上做真实状态迁移并记录释放事件与当轮上电事件；
唯一插座被保护旧托盘占用时只生成预约单，不释放、不上电给新单。
"""
from __future__ import annotations

from .model import (
    CrewLicense,
    GateCheck,
    GateReport,
    ReleaseEvent,
    Reservation,
    SignedSequence,
    SimulatedRack,
)


def run_delivery_gate(
    *,
    rack: SimulatedRack,
    crew: CrewLicense,
    sequence: SignedSequence,
    order_id: str,
    tray_id: str,
    round_id: str,
    now,
) -> GateReport:
    checks: list[GateCheck] = []

    # 1. 班组许可证
    crew_ok = crew.valid_at(now, rack.rack_id)
    checks.append(
        GateCheck(
            name="crew_license",
            passed=crew_ok,
            detail=(
                f"班组 {crew.crew_id}《{crew.name}》执照 {crew.license_id}，"
                f"有效期至 {crew.valid_until.date()}，授权台架 {crew.authorized_racks}；"
                f"当前时刻 {now.isoformat()} "
                + ("有效且在授权范围内" if crew_ok else "无效或未授权该台架")
            ),
        )
    )

    # 2. 台架许可证
    rack_ok = rack.rack_license.valid_at(now)
    checks.append(
        GateCheck(
            name="rack_license",
            passed=rack_ok,
            detail=(
                f"台架 {rack.rack_id} 许可证 {rack.rack_license.license_id}，"
                f"有效期 {rack.rack_license.valid_from.date()} ~ {rack.rack_license.valid_until.date()}；"
                + ("当前有效" if rack_ok else "已过期/未生效")
            ),
        )
    )

    # 3. 签名次序
    sig_ok = sequence.verify() and sequence.verdict == "FEASIBLE" and bool(sequence.entries)
    checks.append(
        GateCheck(
            name="signed_sequence",
            passed=sig_ok,
            detail=(
                f"签核人 {sequence.signer} 签出次序 {sequence.seq_id}（轮次 {sequence.round_id}），"
                f"步骤 {[e.cid for e in sequence.entries]}；"
                + ("规范哈希复核通过" if sequence.verify() else "签名哈希复核失败")
                + f"；verdict={sequence.verdict}"
            ),
        )
    )

    # 4. 空插座
    free = rack.free_sockets()
    chosen = sorted(free, key=lambda s: s.socket_id)[0] if free else None
    if chosen is not None:
        socket_detail = f"发现空插座 {chosen.socket_id}（共 {len(rack.sockets)} 个测试插座，{len(free)} 个空闲），选定该座"
        socket_ok = True
    else:
        occupied = sorted(rack.sockets.values(), key=lambda s: s.socket_id)
        occ_desc = "; ".join(
            f"{s.socket_id}={s.tray_id or '?'}({s.customer or '未知客户'}"
            f"{'，保护中' if s.protected else ''}{'，在用' if s.in_use else ''})"
            for s in occupied
        )
        socket_detail = f"没有空测试插座；当前插座占用：{occ_desc}"
        socket_ok = False
    checks.append(GateCheck(name="empty_socket", passed=socket_ok, detail=socket_detail))

    # 5. 上一客户保护中的在用托盘不得被触动
    protected = rack.protected_trays()
    if chosen is not None:
        touch_ok = not chosen.protected and not chosen.in_use
        prot_desc = "; ".join(
            f"{s.socket_id} 上 {s.tray_id}（客户 {s.customer}）"
            f"{'处于保护+在用' if (s.protected and s.in_use) else ('保护中' if s.protected else '在用')}"
            for s in protected
        ) or "无登记的受保护托盘"
        checks.append(
            GateCheck(
                name="protected_previous_tray",
                passed=touch_ok,
                detail=f"受保护旧托盘位置：{prot_desc}；本次选择 {chosen.socket_id}，与其不同，不移动、不覆盖、不断电。",
            )
        )
    else:
        # 没有空座时，所有占用座都不得被强占；保护托盘正是阻塞原因
        prot_desc = "; ".join(
            f"{s.socket_id} 上 {s.tray_id}（客户 {s.customer}，保护={s.protected}，在用={s.in_use}）"
            for s in protected
        )
        checks.append(
            GateCheck(
                name="protected_previous_tray",
                passed=True,
                detail=f"唯一/全部插座被占，其中受保护旧托盘：{prot_desc}；禁止强占，转预约。",
            )
        )

    base = GateReport(
        round_id=round_id,
        rack_id=rack.rack_id,
        order_id=order_id,
        tray_id=tray_id,
        sequence_id=sequence.seq_id,
        at=now,
        checks=checks,
        decision="DENY",
    )

    licenses_ok = crew_ok and rack_ok and sig_ok
    if not licenses_ok:
        power = rack.record_power(
            round_id, False, now, "闸门许可/签名校验未通过，台架不为新单上电"
        )
        base.power_event = power
        base.decision = "DENY"
        return base

    if not socket_ok:
        reservation = Reservation(
            reservation_id=f"RES-{order_id}",
            order_id=order_id,
            round_id=round_id,
            rack_id=rack.rack_id,
            sequence_id=sequence.seq_id,
            reason="NO_FREE_TEST_SOCKET_OCCUPIED_BY_PROTECTED_TRAY",
            waiting_for="释放出一个空测试插座（且不触动上一客户保护托盘）",
            created_at=now,
        )
        rack_pwr = rack.record_power(
            round_id,
            False,
            now,
            "唯一测试插座被上一客户保护中的在用托盘占用，新单仅预约，模拟台架不为新托盘释放/上电",
        )
        base.decision = "RESERVE"
        base.reservation = reservation
        base.power_event = rack_pwr
        return base

    # 全部通过：在模拟台上完成真实（模拟世界内的）释放迁移
    assert chosen is not None
    release = ReleaseEvent(
        event_id=rack.next_event_id("REL"),
        round_id=round_id,
        rack_id=rack.rack_id,
        socket_id=chosen.socket_id,
        tray_id=tray_id,
        order_id=order_id,
        sequence_id=sequence.seq_id,
        at=now,
        simulated=True,
        detail=f"凭 {sequence.seq_id} 的可行次序通过全部闸门，在模拟台 {rack.rack_id}/{chosen.socket_id} 释放新托盘",
    )
    chosen.occupied = True
    chosen.tray_id = tray_id
    chosen.customer = f"新单客户/{order_id}"
    chosen.protected = False
    chosen.in_use = True
    chosen.note = "本次冷启动/轮次新释放托盘（模拟）"
    rack.release_events.append(release)
    power = rack.record_power(
        round_id,
        True,
        now,
        f"全部附件上电见证完成且闸门通过，台架 {rack.rack_id} 当轮上电，托盘动作已释放",
    )
    base.decision = "RELEASE"
    base.chosen_socket = chosen.socket_id
    base.release = release
    base.power_event = power
    return base
