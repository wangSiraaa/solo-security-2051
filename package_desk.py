"""Offline receipt book for component builds and installation reports."""
import argparse
import json
import re
from pathlib import Path


def read_book(path):
    if not path.exists():
        return {"components": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save_book(path, contents):
    staging = path.with_suffix(path.suffix + ".writing")
    staging.write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")
    staging.replace(path)


def record_build(book, name, version, supplier, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise SystemExit("invalid public build digest")
    builds = [b for b in book["components"] if (b["name"], b["version"]) == (name, version)]
    if any(b["digest"] == digest for b in builds):
        raise SystemExit("build already exists")
    build = dict(name=name, version=version, supplier=supplier, digest=digest, reports=[])
    book["components"].append(build)
    return build


def install_report(book, digest, service, report):
    matches = [b for b in book["components"] if b["digest"] == digest]
    if len(matches) != 1:
        raise SystemExit("report must identify exactly one recorded build")
    note = dict(service=service, report=report)
    matches[0]["reports"].append(note)
    return note


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", type=Path, default=Path("packages.json"))
    actions = parser.add_subparsers(dest="action", required=True)
    for action, fields in (("register", ("name", "version", "supplier", "digest")),
                           ("report", ("digest", "service", "report")),
                           ("show", ("name", "version"))):
        sub = actions.add_parser(action)
        for field in fields:
            sub.add_argument(field)
    a = parser.parse_args()
    book = read_book(a.book)
    if a.action == "register":
        result = record_build(book, a.name, a.version, a.supplier, a.digest)
    elif a.action == "report":
        result = install_report(book, a.digest, a.service, a.report)
    else:
        result = [b for b in book["components"] if (b["name"], b["version"]) == (a.name, a.version)]
    if a.action != "show":
        save_book(a.book, book)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
