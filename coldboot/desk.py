"""依赖回执台适配层。

直接加载仓库根目录下题目已提供的 ``package_desk.py``（同一套登记/回执 API），
把合成世界的版本、供方、装机模拟设备与两份“上次完成报告”写入 ``packages.json``。
核验引擎只从回执台读取供货/装机溯源与历史报告，绝不把历史报告当作本轮证据。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

from . import catalog as C

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOOK = PROJECT_ROOT / "packages.json"

_spec = importlib.util.spec_from_file_location("package_desk", PROJECT_ROOT / "package_desk.py")
package_desk = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(package_desk)  # type: ignore[union-attr]


def receipt_specs_with_digests() -> list[dict[str, Any]]:
    out = []
    for spec in C.RECEIPT_SPECS:
        s = dict(spec)
        s["digest"] = C.receipt_digest(s["name"], s["version"], s["supplier"])
        out.append(s)
    return out


def ensure_seeded(book_path: Path | str = DEFAULT_BOOK) -> dict[str, Any]:
    """幂等播种回执台账，返回台账内容。"""
    book_path = Path(book_path)
    book = package_desk.read_book(book_path)
    existing_digests = {b.get("digest") for b in book.get("components", [])}
    for spec in receipt_specs_with_digests():
        if spec["digest"] not in existing_digests:
            package_desk.record_build(
                book, spec["name"], spec["version"], spec["supplier"], spec["digest"]
            )
        build = next(b for b in book["components"] if b["digest"] == spec["digest"])
        have = {(r.get("service"), r.get("report")) for r in build.get("reports", [])}
        if spec.get("prior_report"):
            pr = spec["prior_report"]
            if (pr["service"], pr["text"]) not in have:
                package_desk.install_report(book, spec["digest"], pr["service"], pr["text"])
        if spec.get("install_note"):
            key = (spec["device"], spec["install_note"])
            if key not in have:
                package_desk.install_report(book, spec["digest"], spec["device"], spec["install_note"])
    package_desk.save_book(book_path, book)
    return book


def load_book(book_path: Path | str = DEFAULT_BOOK) -> dict[str, Any]:
    return package_desk.read_book(Path(book_path))


def query_version(name: str, version: str, book: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    book = book or load_book()
    return [b for b in book.get("components", []) if b.get("name") == name and b.get("version") == version]


def receipt_index(book: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """cid -> 回执记录（含供方、digest、装机设备/报告列表）。"""
    book = book or load_book()
    index: dict[str, dict[str, Any]] = {}
    for spec in receipt_specs_with_digests():
        matches = [b for b in book.get("components", []) if b.get("digest") == spec["digest"]]
        build = matches[0] if matches else None
        services = sorted({r.get("service", "") for r in (build or {}).get("reports", []) if r.get("service")})
        index[spec["cid"]] = {
            "cid": spec["cid"],
            "name": spec["name"],
            "version": spec["version"],
            "supplier": spec["supplier"],
            "digest": spec["digest"],
            "device": spec["device"],
            "rack": spec["rack"],
            "receipt_build": build,
            "installed_services": services,
            "reports": (build or {}).get("reports", []),
        }
    return index


def prior_report_evidences(book: dict[str, Any] | None = None, round_id: str = C.ROUND_CB):
    """把台账中所有历史完成/装机报告转成“不被本轮采纳”的证据对象。"""
    from .model import Evidence, KIND_PRIOR

    book = book or load_book()
    from datetime import timezone, timedelta

    cst = timezone(timedelta(hours=8))
    rejected = []
    for spec in receipt_specs_with_digests():
        build = next((b for b in book.get("components", []) if b.get("digest") == spec["digest"]), None)
        if not build:
            continue
        for i, rep in enumerate(build.get("reports", [])):
            text = rep.get("report", "")
            is_prior = "上次完成报告" in text or "前次运行正常" in text
            rejected.append(
                Evidence(
                    eid=f"LEDGER-REPORT-{spec['cid']}-{i+1:02d}",
                    kind=KIND_PRIOR,
                    issuer=f"回执台账/供应方报告：{spec['supplier']}",
                    round_id=round_id,
                    valid_from=None,
                    valid_until=None,
                    payload={
                        "cid": spec["cid"],
                        "name": spec["name"],
                        "version": spec["version"],
                        "service": rep.get("service"),
                        "report_text": text,
                        "classification": "prior_run_completion_report" if is_prior else "install_record",
                    },
                    admitted=False,
                    note=(
                        "供应方报来的“前次运行正常”是既往轮次结论，不得当作本次冷启动已有的核验"
                        if is_prior
                        else "装机登记记录，不是上电核验见证"
                    ),
                )
            )
    return rejected


def dump_book_json(book: dict[str, Any] | None = None) -> str:
    return json.dumps(book or load_book(), ensure_ascii=False, indent=2)
