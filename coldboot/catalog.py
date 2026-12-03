"""合成试验世界的唯一事实源：时间线、回执登记、启动策略、台架布局与合同。

所有人物/供方/设备均为离线合成数据；时间戳固定在 2026-12-03（东八区），
便于重复运行与审计。
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))


def dt(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=CST)


def receipt_digest(name: str, version: str, supplier: str) -> str:
    return hashlib.sha256(f"receipt-build|{name}|{version}|{supplier}".encode("utf-8")).hexdigest()


# ---- 时间线 -----------------------------------------------------------------

T_CB_TOOL_GEN = dt(2026, 12, 3, 9, 2, 0)          # 工具当场签发引导许可
T_CB_TOOL_UNTIL = dt(2026, 12, 3, 9, 32, 0)        # 明确有效期 30 分钟
T_CB_AS_OF = dt(2026, 12, 3, 9, 5, 0)               # 验件人开始按当前证据推导
T_CB_SIGN = dt(2026, 12, 3, 9, 10, 0)
T_CB_RELEASE = dt(2026, 12, 3, 9, 12, 0)

T_SOLE_AS_OF = dt(2026, 12, 3, 9, 15, 0)
T_SOLE_GATE = dt(2026, 12, 3, 9, 18, 0)

T_FAULT = dt(2026, 12, 3, 10, 0, 0)                # 同一试架故障
T_RST_START = dt(2026, 12, 3, 10, 5, 0)            # 故障重启轮次起点
T_PAD_REVERIFY_A = dt(2026, 12, 3, 10, 8, 0)      # 方案A 上架前复验
T_PLAN_A_RELEASE = dt(2026, 12, 3, 10, 20, 0)

T_B_DISPATCH = dt(2026, 12, 3, 10, 5, 0)
T_B_ARRIVE = dt(2026, 12, 3, 10, 47, 0)            # 临时工具真正到场（+42 分钟）
T_B_PERMIT_GEN = dt(2026, 12, 3, 10, 48, 0)
T_B_PERMIT_UNTIL = dt(2026, 12, 3, 11, 18, 0)
T_B_RELEASE = dt(2026, 12, 3, 10, 55, 0)

T_OUT3_OUTAGE = dt(2026, 12, 3, 11, 20, 0)         # 新停电轮次
T_OUT3_RESTORE = dt(2026, 12, 3, 11, 25, 0)
T_OUT3_PAD_REVERIFY = dt(2026, 12, 3, 11, 28, 0)   # 固定垫本轮复验
T_OUT3_PAD_UNTIL = dt(2026, 12, 4, 11, 28, 0)
T_OUT3_TOOL_GEN = dt(2026, 12, 3, 11, 29, 0)       # 机房工具当场生成许可
T_OUT3_TOOL_UNTIL = dt(2026, 12, 3, 11, 59, 0)     # 30 分钟有效
T_OUT3_AS_OF = dt(2026, 12, 3, 11, 30, 0)
T_OUT3_RELEASE = dt(2026, 12, 3, 11, 36, 0)

# ---- 轮次 / 主体编号 ---------------------------------------------------------

ROUND_CB = "CB-20261203-01"
ROUND_CB_SOLE = "CB-20261203-01/SOLE-SOCKET"
ROUND_RST_A = "RST-A-20261203"
ROUND_RST_B = "RST-B-20261203"
ROUND_OUT3 = "OUT-20261203-03"

RACK_01 = "SIM-RACK-01"
RACK_02 = "SIM-RACK-02"

CREW_ID = "CREW-DELIVERY-03"
CREW_NAME = "交付班组·三号班（合成）"
CREW_LIC = "CREW-LIC-D3-2026"
VERIFIER = "验件人·陆检 / VERIFIER-01（合成）"

RACK_LIC_01 = "RACK-LIC-2026-007"
RACK_LIC_02 = "RACK-LIC-2026-012"
LIC_VALID_FROM = dt(2026, 1, 1)
LIC_VALID_UNTIL = dt(2026, 12, 31, 23, 59)

# ---- 回执台登记项（某版本 / 谁供货 / 装到哪台模拟设备） ----------------------

RECEIPT_SPECS = [
    {
        "cid": "JIA",
        "name": "display-attachment-jia",
        "version": "1.4.0",
        "supplier": "甲供方·华宸展陈合成附件",
        "device": "SIM-DEV-JIA",
        "rack": RACK_01,
        "label": "甲（唯一前件：乙已核验）",
        "code_ref": "registered://jia/display-attachment-jia/1.4.0",
        "self_check_claim": "开箱箱面标注：甲组件已自检（供应方主张，非本轮见证）",
        "prior_report": {
            "service": "SIM-DEV-JIA",
            "text": "PREV-RUN-009 上次完成报告：甲“前次运行正常”，上电核验通过（2026-12-02 17:40）",
        },
        "install_note": "装机登记：甲版本 1.4.0 装到模拟设备 SIM-DEV-JIA / 试架 SIM-RACK-01（装机本身不等于上电核验）",
    },
    {
        "cid": "YI",
        "name": "display-attachment-yi",
        "version": "2.1.0",
        "supplier": "乙供方·砺成展陈合成附件",
        "device": "SIM-DEV-YI",
        "rack": RACK_01,
        "label": "乙（见到甲或校验工具的照会即可开始）",
        "code_ref": "registered://yi/display-attachment-yi/2.1.0",
        "self_check_claim": "开箱箱面标注：乙组件已自检（供应方主张，非本轮见证）",
        "prior_report": {
            "service": "SIM-DEV-YI",
            "text": "PREV-RUN-009 上次完成报告：乙“前次运行正常”，上电核验通过（2026-12-02 17:42）",
        },
        "install_note": "装机登记：乙版本 2.1.0 装到模拟设备 SIM-DEV-YI / 试架 SIM-RACK-01（装机本身不等于上电核验）",
    },
    {
        "cid": "OUT-A",
        "name": "display-attachment-out-a",
        "version": "3.1.0",
        "supplier": "南屏·展陈保护合成供方",
        "device": "SIM-DEV-OUT-A",
        "rack": RACK_01,
        "label": "附件一·垫承型（备选：独立安全垫 / 旧移动工具许可）",
        "code_ref": "registered://out-a/display-attachment-out-a/3.1.0",
        "self_check_claim": "装箱单标注：附件一自检合格（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：附件一 3.1.0 装到 SIM-DEV-OUT-A / SIM-RACK-01 安装位 ATT-MOUNT-1",
    },
    {
        "cid": "OUT-B",
        "name": "display-attachment-out-b",
        "version": "2.4.1",
        "supplier": "北桥·展陈保护合成供方",
        "device": "SIM-DEV-OUT-B",
        "rack": RACK_01,
        "label": "附件二·照会中继型（备选：附件一照会 / 备用垫）",
        "code_ref": "registered://out-b/display-attachment-out-b/2.4.1",
        "self_check_claim": "装箱单标注：附件二自检合格（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：附件二 2.4.1 装到 SIM-DEV-OUT-B / SIM-RACK-01 安装位 ATT-MOUNT-2",
    },
    {
        "cid": "OUT-C",
        "name": "display-attachment-out-c",
        "version": "5.0.2",
        "supplier": "东岭·展陈保护合成供方",
        "device": "SIM-DEV-OUT-C",
        "rack": RACK_01,
        "label": "附件三·许可引导型（备选：机房工具当场许可 / 临时工具许可）",
        "code_ref": "registered://out-c/display-attachment-out-c/5.0.2",
        "self_check_claim": "装箱单标注：附件三自检合格（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：附件三 5.0.2 装到 SIM-DEV-OUT-C / SIM-RACK-01 安装位 ATT-MOUNT-3",
    },
    {
        "cid": "REC-A1",
        "name": "display-attachment-rec-a1",
        "version": "1.0.0",
        "supplier": "同批恢复附件供方·松涛",
        "device": "SIM-DEV-REC-A1",
        "rack": RACK_01,
        "label": "方案A恢复批①·垫锚附件",
        "code_ref": "registered://rec-a1/display-attachment-rec-a1/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：恢复批附件①装到 SIM-DEV-REC-A1 / SIM-RACK-01",
    },
    {
        "cid": "REC-A2",
        "name": "display-attachment-rec-a2",
        "version": "1.0.0",
        "supplier": "同批恢复附件供方·松涛",
        "device": "SIM-DEV-REC-A2",
        "rack": RACK_01,
        "label": "方案A恢复批②·照会附件",
        "code_ref": "registered://rec-a2/display-attachment-rec-a2/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：恢复批附件②装到 SIM-DEV-REC-A2 / SIM-RACK-01",
    },
    {
        "cid": "REC-A3",
        "name": "display-attachment-rec-a3",
        "version": "1.0.0",
        "supplier": "同批恢复附件供方·松涛",
        "device": "SIM-DEV-REC-A3",
        "rack": RACK_01,
        "label": "方案A恢复批③·链中继附件",
        "code_ref": "registered://rec-a3/display-attachment-rec-a3/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：恢复批附件③装到 SIM-DEV-REC-A3 / SIM-RACK-01",
    },
    {
        "cid": "TB1",
        "name": "display-attachment-tb1",
        "version": "1.0.0",
        "supplier": "临时工具恢复批供方·竹坞",
        "device": "SIM-DEV-TB1",
        "rack": RACK_01,
        "label": "方案B恢复批①·工具许可附件",
        "code_ref": "registered://tb1/display-attachment-tb1/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：工具恢复批附件①装到 SIM-DEV-TB1 / SIM-RACK-01",
    },
    {
        "cid": "TB2",
        "name": "display-attachment-tb2",
        "version": "1.0.0",
        "supplier": "临时工具恢复批供方·竹坞",
        "device": "SIM-DEV-TB2",
        "rack": RACK_01,
        "label": "方案B恢复批②·照会附件",
        "code_ref": "registered://tb2/display-attachment-tb2/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：工具恢复批附件②装到 SIM-DEV-TB2 / SIM-RACK-01",
    },
    {
        "cid": "TB3",
        "name": "display-attachment-tb3",
        "version": "1.0.0",
        "supplier": "临时工具恢复批供方·竹坞",
        "device": "SIM-DEV-TB3",
        "rack": RACK_01,
        "label": "方案B恢复批③·链中继附件",
        "code_ref": "registered://tb3/display-attachment-tb3/1.0.0",
        "self_check_claim": "装箱单标注：已自检（主张，非本轮见证）",
        "prior_report": None,
        "install_note": "装机登记：工具恢复批附件③装到 SIM-DEV-TB3 / SIM-RACK-01",
    },
]

RECEIPT_BY_CID = {s["cid"]: s for s in RECEIPT_SPECS}

# ---- 核心甲/乙策略（声明式 OR 备选） ----------------------------------------

CORE_POLICY_SPEC = {
    "JIA": [
        ("attestation", "YI", "甲的唯一前件：乙已核验后发出的照会"),
    ],
    "YI": [
        ("attestation", "JIA", "乙的备选①：看到甲核验后发出的照会（与甲构成互锁）"),
        ("tool_bootstrap_permit", "VT-SITE-01", "乙的备选②：看到机房校验工具 VT-SITE-01 当场生成、在有效期内的引导许可（工具照会）"),
    ],
}

CORE_TOOL = {"tool_id": "VT-SITE-01", "permit_eid": "PERMIT-CB1-7F3A", "nonce": "cb1-7f3a9c21"}

# ---- 最终新停电轮次：三个附件、互不相同的任一启动条件 ------------------------

OUT3_POLICY_SPEC = {
    "OUT-A": [
        ("independent_safety_pad", "PAD-FIXED-01", "附件一备选①：独立已确认安全垫 PAD-FIXED-01（故障后固定上架并本轮复验）"),
        ("tool_bootstrap_permit", "VT-RETIRED-01", "附件一备选②：已退役移动工具 VT-RETIRED-01 的许可（本轮现场不存在）"),
    ],
    "OUT-B": [
        ("component_attestation", "OUT-A", "附件二备选①：附件一成功核验后才发出的照会"),
        ("independent_safety_pad", "PAD-SPARE-9", "附件二备选②：机房备用垫 PAD-SPARE-9（本轮未做独立确认/复验）"),
    ],
    "OUT-C": [
        ("tool_bootstrap_permit", "VT-SITE-03", "附件三备选①：机房校验工具 VT-SITE-03 在新停电轮次当场生成、带明确有效期的引导许可"),
        ("tool_bootstrap_permit", "VT-TEMP-02", "附件三备选②：故障后派发的临时工具 VT-TEMP-02（方案A下不留场，本轮无许可）"),
    ],
}

OUT3_EVIDENCE = {
    "pad_eid": "PAD-EV-OUT3-01",
    "pad_id": "PAD-FIXED-01",
    "pad_confirm_id": "PAD-REVERIFY-OUT3-1128",
    "permit_eid": "PERMIT-OUT3-9K2",
    "tool_id": "VT-SITE-03",
    "nonce": "out3-9k2-5d81",
}

# ---- 方案 A：固定校验垫 ------------------------------------------------------

PLAN_A = {
    "plan_id": "A_FIXED_PAD",
    "pad_id": "PAD-FIXED-01",
    "pad_eid": "PAD-EV-RSTA-A-01",
    "reverify_id": "PAD-REVERIFY-RSTA-1008",
    "capacity_contract_id": "FIXED-CAP-CONTRACT-2026Q4",
    "original_seats": 2,
    "effective_fixed_orders_with_pad": 1,
    "contract_clause": "固定校验垫长期占一个容量座，按容量约定少接一家固定试单（固定试单承诺 2 家 → 1 家）",
    "bookings": [
        {"order_id": "FIXED-ORDER-A1", "customer": "固定试单客户·甲", "at": T_RST_START},
        {"order_id": "FIXED-ORDER-A2", "customer": "固定试单客户·乙", "at": T_RST_START},
    ],
    "recovery_policy": {
        "REC-A1": [("independent_safety_pad", "PAD-FIXED-01", "同批附件①：直接依赖固定垫本轮复验证据")],
        "REC-A2": [("component_attestation", "REC-A1", "同批附件②：依赖①核验后照会")],
        "REC-A3": [("component_attestation", "REC-A2", "同批附件③：依赖②核验后照会")],
    },
    "recovery_tray": "TRAY-RSTA-RECOVER-A",
    "recovery_order": "ORDER-RSTA-REC-A",
}

# ---- 方案 B：空座保收入托盘 + 临时工具到场 -----------------------------------

PLAN_B = {
    "plan_id": "B_EMPTY_SEAT_TOOL_DISPATCH",
    "temp_tool_id": "VT-TEMP-02",
    "dispatch_at": T_B_DISPATCH,
    "arrive_at": T_B_ARRIVE,
    "permit_eid": "PERMIT-RSTB-4B77",
    "revenue_order_id": "REV-ORDER-2026-002",
    "revenue_tray": "TRAY-REV-PAID-2",
    "revenue_customer": "已获收入的第二托盘客户",
    "revenue_seat": "CAP-SEAT-1",
    "new_orders": [
        {"order_id": "NEW-TRIAL-B1", "tray_id": "TRAY-B1"},
        {"order_id": "NEW-TRIAL-B2", "tray_id": "TRAY-B2"},
    ],
    "recovery_policy": {
        "TB1": [("tool_bootstrap_permit", "VT-TEMP-02", "恢复批①：依赖临时工具到场后当场生成的许可")],
        "TB2": [("component_attestation", "TB1", "恢复批②：依赖①核验后照会")],
        "TB3": [("component_attestation", "TB2", "恢复批③：依赖②核验后照会")],
    },
}

# ---- 交付场景里的托盘 / 插座布局 ---------------------------------------------

CB1_LAYOUT = {
    "rack_id": RACK_01,
    "sockets": [
        {"socket_id": "SOCK-1", "occupied": True, "tray_id": "TRAY-PREV-CUST09",
         "customer": "上一客户 CUST-PREV-09", "protected": True, "in_use": True,
         "note": "上一客户要保护的正在用托盘，全程不得触动"},
        {"socket_id": "SOCK-2", "occupied": False, "note": "空测试插座"},
        {"socket_id": "SOCK-3", "occupied": False, "note": "空测试插座"},
    ],
    "order_id": "ORDER-CB1-NEW",
    "tray_id": "TRAY-CB1-NEW",
}

SOLE_LAYOUT = {
    "rack_id": RACK_02,
    "sockets": [
        {"socket_id": "SOCK-ONLY", "occupied": True, "tray_id": "TRAY-PREV-SOLE",
         "customer": "上一客户 CUST-PREV-11", "protected": True, "in_use": True,
         "note": "唯一测试插座被上一客户保护中的在用托盘占着"},
    ],
    "order_id": "ORDER-CB1-RES",
    "tray_id": "TRAY-CB1-RESERVED",
}

OUT3_LAYOUT = {
    "rack_id": RACK_01,
    "capacity_seats": [
        {"seat_id": "SEAT-PAD", "occupant_kind": "fixed_pad", "occupant_id": "PAD-FIXED-01",
         "note": "方案A：独立校验垫长期固定在此容量座"},
        {"seat_id": "CAP-SEAT-2", "occupant_kind": "free", "note": "剩余固定试单容量座（合同承诺降为 1 家）"},
    ],
    "sockets": [
        {"socket_id": "SOCK-1", "occupied": True, "tray_id": "TRAY-PREV-CUST09",
         "customer": "上一客户 CUST-PREV-09", "protected": True, "in_use": True,
         "note": "跨停电轮次仍需保护的在用托盘"},
        {"socket_id": "SOCK-2", "occupied": True, "tray_id": "TRAY-CB1-NEW",
         "customer": "CB-01 新单客户", "protected": False, "in_use": False,
         "note": "CB-01 已释放托盘，待流转（不影响本次选座）"},
        {"socket_id": "SOCK-3", "occupied": False, "note": "空测试插座，OUT-3 释放目标"},
    ],
    "order_id": "ORDER-OUT3-01",
    "tray_id": "TRAY-OUT3-NEW",
}

PLAN_A_LAYOUT = {
    "rack_id": RACK_01,
    "capacity_seats": [
        {"seat_id": "CAP-SEAT-1", "occupant_kind": "fixed_pad", "occupant_id": "PAD-FIXED-01",
         "note": "故障重启后把独立校验垫固定上架"},
        {"seat_id": "CAP-SEAT-2", "occupant_kind": "free", "note": "仅余 1 个固定试单容量"},
    ],
    "sockets": [
        {"socket_id": "SOCK-R1", "occupied": False, "note": "恢复释放用空插座"},
        {"socket_id": "SOCK-R2", "occupied": False, "note": "空插座"},
    ],
}

PLAN_B_LAYOUT = {
    "rack_id": RACK_01,
    "capacity_seats": [
        {"seat_id": "CAP-SEAT-1", "occupant_kind": "paid_revenue_tray", "occupant_id": PLAN_B["revenue_tray"],
         "note": "平时空出/保留给已获收入的第二托盘，不放校验垫"},
        {"seat_id": "CAP-SEAT-2", "occupant_kind": "free", "note": "空闲容量座"},
    ],
    "sockets": [
        {"socket_id": "SOCK-R1", "occupied": False, "note": "临时工具到场后恢复释放用"},
        {"socket_id": "SOCK-R2", "occupied": False, "note": "第二张新试单释放用"},
    ],
}
