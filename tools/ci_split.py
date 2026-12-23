#!/usr/bin/env python
"""Which test files reach no decoder kernel: the list the CI job with the JIT off leaves out.

``MMW60_NO_JIT`` changes the BCC Viterbi kernel and the LDPC min-sum kernel and nothing else, so a
test file that reaches neither is the same file with the JIT on or off.  ``tests/conftest.py`` counts
every decoder call and every interpreter a test starts; this tool reads what it counted.

    pytest --decoding-report report.jsonl          # the whole suite, once
    python tools/ci_split.py report.jsonl          # the table, file by file
    python tools/ci_split.py report.jsonl --write  # and tests/kernel_free.txt

Several reports are read as one (a test in a later report replaces the same test in an earlier one):
a long run need not be repeated for one new test file.

A file is listed when every one of its tests made no decoder call, started no other interpreter
(the count cannot follow it there) and used no fixture that did either, and the file's own text does
not name the JIT.  The report must cover every test file: a file the report has not seen is not
listed, and a report that misses files is refused with --write.

The list is then confirmed the way CI holds it: ``pytest --kernel-free-only`` runs the listed files
in a process where nothing else has run (no result of an earlier file sits in a cache), and a listed
test that decodes fails there.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TESTS = REPO / "tests"
OUT = TESTS / "kernel_free.txt"
#: a test file whose text names the JIT is about the JIT, whatever it was seen to call
NAMES_THE_JIT = re.compile(r"numba|NO_JIT")


def read(*paths: Path) -> list[dict]:
    rows: dict[str, dict] = {}
    for path in paths:
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                r = json.loads(ln)
                rows[r["test"]] = r
    return list(rows.values())


def by_file(rows: list[dict]) -> dict[str, dict]:
    """Per test file: tests, seconds, and why it is not kernel-free (empty = it is)."""
    out: dict[str, dict] = {}
    for r in rows:
        f = out.setdefault(r["file"], {"tests": 0, "seconds": 0.0, "decoding": 0, "processes": 0, "fixtures": set()})
        f["tests"] += 1
        f["seconds"] += r["seconds"]
        f["decoding"] += r["decoder_calls"] > 0
        f["processes"] += r["processes"] > 0
        f["fixtures"] |= set(r["fixtures"])
    for name, f in out.items():
        why = []
        if f["decoding"]:
            why.append(f"{f['decoding']} test(s) decode")
        if f["processes"]:
            why.append(f"{f['processes']} test(s) start a process")
        if f["fixtures"]:
            why.append("fixture " + ", ".join(sorted(f["fixtures"])) + " decodes or starts a process")
        path = TESTS / name
        if path.exists() and NAMES_THE_JIT.search(path.read_text(encoding="utf-8")):
            why.append("its text names the JIT")
        f["why"] = why
    return out


def document(files: dict[str, dict], jit: str) -> str:
    free = sorted(n for n, f in files.items() if not f["why"])
    total = sum(f["seconds"] for f in files.values())
    saved = sum(files[n]["seconds"] for n in free)
    head = [
        "# Test files that reach no decoder kernel: the same with the JIT on or off.",
        "# The CI job with the JIT off leaves them out (pytest --decoding-only); the jobs with the JIT on",
        "# run them in a process of their own (pytest --kernel-free-only), where a listed test that",
        "# decodes, starts another interpreter or uses a fixture that did either fails (tests/conftest.py).",
        "# Written by tools/ci_split.py from a pytest --decoding-report of the whole suite; do not edit by",
        "# hand, and a file that is not here simply runs everywhere.",
        f"# The report it was written from: {sum(f['tests'] for f in files.values())} tests in {len(files)} files, "
        f"{total:.0f} s with the JIT {jit};",
        f"# these {len(free)} files hold {sum(files[n]['tests'] for n in free)} tests and {saved:.0f} s of it.",
    ]
    return "\n".join(head + free) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("report", type=Path, nargs="+")
    ap.add_argument("--jit", choices=("on", "off"), default="off", help="how the report's run had the JIT")
    ap.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(REPO)}")
    a = ap.parse_args(argv)
    files = by_file(read(*a.report))
    for name in sorted(files, key=lambda n: -files[n]["seconds"]):
        f = files[name]
        print(f"{name:30s} {f['tests']:4d} tests {f['seconds']:8.1f} s  "
              + ("kernel-free" if not f["why"] else "; ".join(f["why"])))
    free = [n for n, f in files.items() if not f["why"]]
    total = sum(f["seconds"] for f in files.values())
    print(f"kernel-free: {len(free)} of {len(files)} files, {sum(files[n]['tests'] for n in free)} of "
          f"{sum(f['tests'] for f in files.values())} tests, "
          f"{sum(files[n]['seconds'] for n in free):.0f} of {total:.0f} s")
    missing = sorted(p.name for p in TESTS.glob("test_*.py") if p.name not in files)
    if missing:
        print("not in the report (not listed): " + ", ".join(missing))
    if a.write:
        if missing:
            print("refused: the report does not cover every test file", file=sys.stderr)
            return 1
        OUT.write_text(document(files, a.jit), encoding="utf-8")
        print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
