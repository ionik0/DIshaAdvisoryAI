"""Local offline evaluation. Run with Python 3.11+ from any directory."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORTS = HERE / "reports"
SUITES = {
    "backend": [
        "features/agents", "features/boardroom", "features/calculators",
        "features/verdicts", "features/memory", "features/knowledge",
        "features/plans", "features/quotas",
        "features/admin", "features/billing", "features/consent", "features/consultant",
        "features/privacy", "features/uploads", "features/usage", "adapters/test_counters.py",
        "adapters/test_kb_client.py", "core/test_security.py",
    ],
    "kb": [
        "test_content.py", "test_quality.py", "test_eval_ask.py",
        "features/retrieval", "features/ask", "core/test_security.py",
    ],
}


def parse_results(path, suite):
    rows = []
    for case in ET.parse(path).iter("testcase"):
        state = "pass"
        if case.find("skipped") is not None:
            state = "untested"
        if any(case.find(tag) is not None for tag in ("error", "failure")):
            state = "fail"
        name = case.get("classname", "") + "." + case.attrib["name"]
        rows.append({"id": suite + "/" + name, "status": state})
    if not rows:
        raise ValueError("No checks collected")
    return rows


def execute(suite, work, *, ci=False):
    base = HERE.parent / suite
    python = base / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    xml = work / (suite + ".xml")
    args = [str(python), "-B", str(HERE / "worker.py"), "-p", "no:cacheprovider",
            "-c", str(base / "pyproject.toml"), "--tb=short", "--disable-warnings",
            "--junitxml", str(xml), "--basetemp", str(work / suite)]
    args.extend(str(base / "tests" / item) for item in SUITES[suite])
    if suite == "backend":
        args.append(str(HERE / "scenarios.py"))
        if ci:
            args.extend(["-k", "not test_saved_output"])
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "SYSTEMROOT", "USERPROFILE", "TEMP", "TMP",
                            "LOCALAPPDATA", "APPDATA", "HOME", "WINDIR", "COMSPEC"}}
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", HYPOTHESIS_STORAGE_DIRECTORY=str(work / "hypothesis"))
    result = subprocess.run(args, cwd=HERE, env=env, timeout=300, check=False)
    if result.returncode not in (0, 1):
        raise ValueError(f"pytest exited with code {result.returncode}")
    rows = parse_results(xml, suite)
    if result.returncode and not any(row["status"] == "fail" for row in rows):
        raise ValueError("Test process failed without a recorded failure")
    return rows


def compare(rows, previous):
    before = {row["id"]: row["status"] for row in previous}
    after = {row["id"]: row["status"] for row in rows}
    return [f"{key}  {before.get(key, 'absent')} → {after.get(key, 'absent')}"
            for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)]


def render(report):
    rows = report["checks"]
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             ('<title>Disha offline checks</title><style>body{font:16px/1.6 system-ui;max-width:1050px;'
             'margin:4% auto;padding:0 20px;color:#172338}li{overflow-wrap:anywhere}summary{cursor:pointer;'
             'font-weight:bold;padding:10px}details{border-top:1px solid #ccc}h1{margin-bottom:0}</style>'),
             '<h1>Disha · Offline checks</h1>', escape(report["time"]),
             ('<p>Boardroom replays are scripted. See the answer report for separate AI checks. '
             'Live retrieval and production performance are untested.</p>')]
    for error in report["errors"]:
        parts.append("<p><strong>Incomplete run</strong> " + escape(error) + "</p>")
    parts.append("<p>" + ("No baseline selected." if report["baseline"] is None else
                           "Compared with " + escape(report["baseline"])) + "</p>")
    for state in ("fail", "untested", "changes", "pass"):
        names = (report["changes"] if state == "changes" else
                 [row["id"] for row in rows if row["status"] == state])
        opened = " open" if names and state != "pass" else ""
        parts.append(f"<details{opened}><summary>{state.upper()} ({len(names)})</summary><ul>")
        parts.extend("<li>" + escape(name) + "</li>" for name in names)
        parts.append("</ul></details>")
    return "\n".join(parts) + "</html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous JSON report")
    parser.add_argument("--ci", action="store_true", help="Exclude local saved response checks")
    parser.add_argument("--summary-input", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    baseline = None
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        if baseline.get("errors") != [] or not baseline.get("checks"):
            parser.error("Choose a complete baseline")
    REPORTS.mkdir(exist_ok=True)
    rows, errors = [], []
    with tempfile.TemporaryDirectory(dir=REPORTS) as temp:
        for suite in SUITES:
            print("Running", suite, flush=True)
            try:
                rows.extend(execute(suite, Path(temp), ci=args.ci))
            except (OSError, subprocess.TimeoutExpired, ET.ParseError, ValueError) as exc:
                errors.append(f"{suite} unavailable — {exc}")
                print(errors[-1])
    now = datetime.now(UTC)
    report = {"time": now.isoformat(), "checks": rows, "errors": errors,
                  "baseline": args.baseline.name if baseline else None,
                  "changes": compare(rows, baseline["checks"]) if baseline else []}
    target = REPORTS / now.strftime("%Y%m%dT%H%M%S%fZ")
    target.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    target.with_suffix(".html").write_text(render(report), encoding="utf-8")
    if args.summary_input:
        args.summary_input.write_text(json.dumps(report), encoding="utf-8")
    print(target.with_suffix(".html"))
    counts = Counter(row["status"] for row in rows)
    print(dict(counts), "-", len(report["changes"]), "changes")
    if counts["fail"]:
        return 1
    return 2 if errors or counts["untested"] else 0


if __name__ == "__main__":
    sys.exit(main())
