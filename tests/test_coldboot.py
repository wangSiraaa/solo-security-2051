"""冷启动核验引擎与场景编排的不变量测试（仅标准库 unittest）。

运行：python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from coldboot import desk  # noqa: E402
from coldboot.audit import query_component_trace, query_rack_power  # noqa: E402
from coldboot.catalog import (  # noqa: E402
    ROUND_CB, ROUND_OUT3, ROUND_RST_A, ROUND_RST_B,
    T_CB_AS_OF, T_CB_TOOL_GEN, T_CB_TOOL_UNTIL, T_B_ARRIVE,
    CREW_ID, CREW_LIC, LIC_VALID_FROM, LIC_VALID_UNTIL, RACK_01,
)
from coldboot.cli import main as cli_main  # noqa: E402
from coldboot.delivery import run_delivery_gate  # noqa: E402
from coldboot.model import (  # noqa: E402
    KIND_ATTEST,
    KIND_PERMIT,
    KIND_PAD,
    Component,
    Condition,
    CrewLicense,
    Evidence,
    RackLicense,
    SimulatedRack,
    SocketState,
)
from coldboot.planner import derive_sequence  # noqa: E402
from coldboot.scenario import run_core, run_final, run_full, run_plan_a, run_plan_b  # noqa: E402


def jia_yi_components():
    jia = Component(
        cid="JIA", name="甲", manifest_index=0,
        receipt_name="display-attachment-jia", receipt_version="1.4.0",
        receipt_digest="a" * 64, supplier="甲供方", device="SIM-DEV-JIA", rack_id=RACK_01,
        label="甲", policy=[Condition(KIND_ATTEST, "YI", "甲唯一前件：乙已核验")],
        verify_seconds=120, code_ref="registered://jia", self_check_claim="箱面写已自检",
    )
    yi = Component(
        cid="YI", name="乙", manifest_index=1,
        receipt_name="display-attachment-yi", receipt_version="2.1.0",
        receipt_digest="b" * 64, supplier="乙供方", device="SIM-DEV-YI", rack_id=RACK_01,
        label="乙", policy=[
            Condition(KIND_ATTEST, "JIA", "乙备选①：甲照会"),
            Condition(KIND_PERMIT, "VT-SITE-01", "乙备选②：工具许可"),
        ],
        verify_seconds=90, code_ref="registered://yi", self_check_claim="箱面写已自检",
    )
    return [jia, yi]


def tool_permit(eid="PERMIT-TEST", valid=True):
    if valid:
        return Evidence(
            eid=eid, kind=KIND_PERMIT, issuer="校验工具", round_id=ROUND_CB, rack_id=RACK_01,
            valid_from=T_CB_TOOL_GEN, valid_until=T_CB_TOOL_UNTIL,
            payload={"tool_id": "VT-SITE-01", "generated_on_site": True},
        )
    return Evidence(
        eid=eid, kind=KIND_PERMIT, issuer="过期工具", round_id=ROUND_CB, rack_id=RACK_01,
        valid_from=T_CB_TOOL_GEN - timedelta(hours=2), valid_until=T_CB_TOOL_GEN - timedelta(minutes=1),
        payload={"tool_id": "VT-SITE-01"},
    )


class PlannerCoreTests(unittest.TestCase):
    def test_only_stale_reports_deadlocks_with_cycle(self):
        stale = [Evidence(
            eid="LEDGER-1", kind="supplier_prior_run_report", issuer="供方", round_id=ROUND_CB,
            payload={"cid": "JIA", "report_text": "前次运行正常"}, admitted=False,
            note="历史报告",
        )]
        res = derive_sequence(ROUND_CB, jia_yi_components(), stale, T_CB_AS_OF)
        self.assertFalse(res.feasible)
        self.assertEqual(res.order_cids(), [])
        self.assertIsNotNone(res.cycle)
        self.assertIn("JIA", res.cycle)
        self.assertIn("YI", res.cycle)
        self.assertTrue(all(not e.admitted for e in res.rejected_evidence))

    def test_tool_permit_breaks_cycle_and_order_is_yi_then_jia(self):
        res = derive_sequence(ROUND_CB, jia_yi_components(), [tool_permit()], T_CB_AS_OF)
        self.assertTrue(res.feasible, res.note)
        self.assertEqual(res.order_cids(), ["YI", "JIA"])
        self.assertTrue(res.cross_check_ok)
        self.assertFalse(res.code_executed)
        yi, jia = res.witnesses
        self.assertEqual(yi.consumed_eid, "PERMIT-TEST")
        self.assertEqual(yi.consumed_kind, KIND_PERMIT)
        self.assertEqual(jia.consumed_eid, f"AT-YI-{ROUND_CB}")
        self.assertEqual(jia.consumed_kind, KIND_ATTEST)
        self.assertLess(yi.seq, jia.seq)
        self.assertTrue(res.sequence.verify())
        self.assertEqual(res.sequence.verdict, "FEASIBLE")

    def test_expired_permit_does_not_break_deadlock(self):
        res = derive_sequence(ROUND_CB, jia_yi_components(),
                              [tool_permit("PERMIT-EXPIRED", valid=False)], T_CB_AS_OF)
        self.assertFalse(res.feasible)
        self.assertIsNotNone(res.cycle)

    def test_independent_pad_root_path(self):
        comps = [
            Component(cid="P1", name="垫件", manifest_index=0, receipt_name="p", receipt_version="1",
                      receipt_digest="c" * 64, supplier="s", device="d1", rack_id=RACK_01, label="P1",
                      policy=[Condition(KIND_PAD, "PAD-1", "独立垫")]),
            Component(cid="P2", name="链件", manifest_index=1, receipt_name="q", receipt_version="1",
                      receipt_digest="d" * 64, supplier="s", device="d2", rack_id=RACK_01, label="P2",
                      policy=[Condition(KIND_ATTEST, "P1", "P1照会")]),
        ]
        pad = Evidence(eid="PAD-EV-1", kind=KIND_PAD, issuer="垫确认台", round_id="R",
                        valid_from=T_CB_AS_OF - timedelta(minutes=5),
                        valid_until=T_CB_AS_OF + timedelta(hours=1),
                        payload={"pad_id": "PAD-1"})
        res = derive_sequence("R", comps, [pad], T_CB_AS_OF)
        self.assertTrue(res.feasible, res.note)
        self.assertEqual(res.order_cids(), ["P1", "P2"])
        self.assertEqual(res.witnesses[0].consumed_eid, "PAD-EV-1")


class DeliveryGateTests(unittest.TestCase):
    def _crew(self):
        return CrewLicense(CREW_ID, "三号班", CREW_LIC, LIC_VALID_FROM, LIC_VALID_UNTIL, [RACK_01])

    def _seq(self):
        res = derive_sequence(ROUND_CB, jia_yi_components(), [tool_permit()], T_CB_AS_OF)
        return res.sequence

    def test_free_socket_releases_and_powers_on(self):
        rack = SimulatedRack(
            RACK_01, RackLicense(RACK_01, "LIC-1", LIC_VALID_FROM, LIC_VALID_UNTIL),
            [SocketState("SOCK-1", occupied=True, tray_id="OLD", customer="旧客户",
                         protected=True, in_use=True),
             SocketState("SOCK-2")],
        )
        gate = run_delivery_gate(rack=rack, crew=self._crew(), sequence=self._seq(),
                                 order_id="O1", tray_id="NEW", round_id=ROUND_CB,
                                 now=T_CB_TOOL_UNTIL)
        self.assertEqual(gate.decision, "RELEASE")
        self.assertEqual(gate.chosen_socket, "SOCK-2")
        self.assertIsNotNone(gate.release)
        self.assertTrue(gate.release.simulated)
        self.assertTrue(gate.power_event.powered)
        self.assertEqual(rack.sockets["SOCK-1"].tray_id, "OLD")  # 保护托盘未动
        self.assertTrue(rack.sockets["SOCK-2"].occupied)
        self.assertEqual(rack.sockets["SOCK-2"].tray_id, "NEW")

    def test_single_occupied_socket_reserves(self):
        rack = SimulatedRack(
            RACK_01, RackLicense(RACK_01, "LIC-1", LIC_VALID_FROM, LIC_VALID_UNTIL),
            [SocketState("SOCK-ONLY", occupied=True, tray_id="OLD-SOLE",
                         customer="旧客户", protected=True, in_use=True)],
        )
        gate = run_delivery_gate(rack=rack, crew=self._crew(), sequence=self._seq(),
                                 order_id="O2", tray_id="NEW2", round_id="R/SOLE",
                                 now=T_CB_TOOL_UNTIL)
        self.assertEqual(gate.decision, "RESERVE")
        self.assertIsNotNone(gate.reservation)
        self.assertEqual(rack.release_events, [])
        self.assertFalse(gate.power_event.powered)
        self.assertEqual(rack.sockets["SOCK-ONLY"].tray_id, "OLD-SOLE")

    def test_expired_crew_license_denies(self):
        crew = CrewLicense(CREW_ID, "三号班", CREW_LIC,
                           LIC_VALID_FROM, T_CB_TOOL_GEN - timedelta(days=1), [RACK_01])
        rack = SimulatedRack(
            RACK_01, RackLicense(RACK_01, "LIC-1", LIC_VALID_FROM, LIC_VALID_UNTIL),
            [SocketState("SOCK-1")],
        )
        gate = run_delivery_gate(rack=rack, crew=crew, sequence=self._seq(),
                                 order_id="O3", tray_id="NEW3", round_id=ROUND_CB,
                                 now=T_CB_TOOL_GEN + timedelta(minutes=10))
        self.assertEqual(gate.decision, "DENY")
        self.assertIsNone(gate.release)


class ScenarioWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.book_path = Path(cls.tmp.name) / "packages.json"
        cls.book = desk.ensure_seeded(cls.book_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_receipt_desk_provenance(self):
        idx = desk.receipt_index(self.book)
        jia = idx["JIA"]
        self.assertEqual(jia["supplier"], "甲供方·华宸展陈合成附件")
        self.assertEqual(jia["device"], "SIM-DEV-JIA")
        self.assertTrue(re.fullmatch(r"[0-9a-f]{64}", jia["digest"]))
        prior = [r for r in jia["reports"] if "上次完成报告" in r["report"]]
        self.assertEqual(len(prior), 1)
        self.assertIn("前次运行正常", prior[0]["report"])

    def test_core_scenario_full(self):
        core = run_core(self.book)
        p = core["positive"]
        self.assertTrue(p.feasible)
        self.assertEqual(p.order_cids(), ["YI", "JIA"])
        self.assertEqual(core["gate_main"].decision, "RELEASE")
        self.assertEqual(core["gate_sole"].decision, "RESERVE")
        self.assertEqual(core["gate_main"].sequence_id, core["gate_sole"].sequence_id)
        # 审计回查
        traces = {ROUND_CB: {w.cid: {
            "started_from_evidence_id": w.consumed_eid,
            "evidence_kind": w.consumed_kind,
            "seq": w.seq} for w in p.witnesses}}
        t = query_component_trace({"component_traces": traces}, ROUND_CB, "JIA")
        self.assertEqual(t["started_from_evidence_id"], f"AT-YI-{ROUND_CB}")
        powers = query_rack_power(
            {"power_ledger": [core["gate_main"].power_event.to_dict(),
                              core["gate_sole"].power_event.to_dict()]},
            RACK_01, ROUND_CB)
        self.assertTrue(any(e["powered"] for e in powers))

    def test_plan_a_contract(self):
        a = run_plan_a()
        self.assertTrue(a["result"].feasible)
        self.assertEqual(a["result"].order_cids(), ["REC-A1", "REC-A2", "REC-A3"])
        self.assertTrue(a["capacity"]["contract_fulfilled"])
        self.assertEqual([x["order_id"] for x in a["capacity"]["accepted"]], ["FIXED-ORDER-A1"])
        self.assertEqual([x["order_id"] for x in a["capacity"]["deferred"]], ["FIXED-ORDER-A2"])
        self.assertEqual(a["gate"].decision, "RELEASE")

    def test_plan_b_wait_and_arrival(self):
        b = run_plan_b()
        self.assertFalse(b["early"].feasible)
        self.assertFalse(b["mid"].feasible)
        self.assertTrue(b["late"].feasible)
        self.assertEqual(b["late"].order_cids(), ["TB1", "TB2", "TB3"])
        self.assertGreaterEqual(b["permit"].valid_from, T_B_ARRIVE)
        self.assertEqual(b["gate1"].decision, "RELEASE")
        self.assertEqual(b["gate2"].decision, "RELEASE")
        self.assertTrue(b["revenue_booking"]["preserved"])
        self.assertTrue(b["contract_fulfilled"])

    def test_final_three_attachments(self):
        f = run_final(self.book)
        r = f["result"]
        self.assertTrue(r.feasible, r.note)
        self.assertEqual(r.order_cids(), ["OUT-A", "OUT-B", "OUT-C"])
        self.assertEqual([w.consumed_kind for w in r.witnesses],
                         [KIND_PAD, KIND_ATTEST, KIND_PERMIT])
        self.assertEqual(f["gate"].decision, "RELEASE")
        self.assertEqual(f["gate"].chosen_socket, "SOCK-3")
        self.assertTrue(f["gate"].power_event.powered)
        self.assertEqual(f["rack"].sockets["SOCK-1"].tray_id, "TRAY-PREV-CUST09")


class EndToEndAndCliTests(unittest.TestCase):
    def test_run_full_writes_artifacts_and_all_checks_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle, paths = run_full(root)
            self.assertTrue(bundle["all_checks_passed"],
                            [c for c in bundle["checks"] if not c["ok"]])
            self.assertEqual(len(bundle["checks"]), 22)
            for key in ("inventory", "result", "audit", "report"):
                self.assertTrue(paths[key].exists(), key)
            inv = json.loads(paths["inventory"].read_text(encoding="utf-8"))
            self.assertIn("manifests", inv)
            audit = json.loads(paths["audit"].read_text(encoding="utf-8"))
            self.assertIn(ROUND_OUT3, audit["component_traces"])
            # CLI trace 子命令
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["trace", "--round", ROUND_CB, "--component", "YI",
                               "--audit", str(paths["audit"])])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["started_from_evidence_id"], "PERMIT-CB1-7F3A")
            # CLI rack 子命令
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli_main(["rack", "--rack", "SIM-RACK-02",
                                "--round", f"{ROUND_CB}/SOLE-SOCKET",
                                "--audit", str(paths["audit"])])
            self.assertEqual(rc2, 0)
            events = json.loads(buf2.getvalue())
            self.assertEqual(events[0]["powered"], False)

    def test_engine_source_never_executes_registered_code(self):
        for name in ("model.py", "planner.py", "delivery.py", "audit.py"):
            src = (PROJECT_ROOT / "coldboot" / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"(?<![\w.])(exec|eval)\s*\(", src),
                              f"{name} 出现动态执行调用")
            self.assertNotIn("subprocess", src)
            self.assertNotIn("importlib", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
