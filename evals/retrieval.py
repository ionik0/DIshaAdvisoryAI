"""Run the existing local KB evaluation or convert its full log to HTML and JSON."""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from run import HERE, REPORTS


def parse(log):
    """Use the KB's own gate decision, never decide from rounded display values."""
    end = re.search(r"GATE: (PASS|FAIL) at gate ([\d.]+)\s*\Z", log)
    if not end or "partial run" in log:
        raise ValueError("Expected one complete KB evaluation log")
    gate = float(end[2])
    groups = {}
    for name in ("English", "Hinglish"):
        header = re.search(rf"^{name}, (\d+) questions:\s*$", log, re.MULTILINE)
        if not header:
            raise ValueError(f"Missing {name} results")
        block = log[header.end():].strip().splitlines()
        for line in block:
            if not line.startswith("gate "):
                break
            match = re.fullmatch(
                r"gate ([\d.]+): hit@3 ([\d.]+) \(line [\d.]+\)\s+"
                r"MRR ([\d.]+) \(line [\d.]+\)\s+off-topic passed "
                r"(\d+)/(\d+) \(line 0\)\s+(PASS|FAIL)", line.strip()
            )
            if match and float(match[1]) == gate:
                groups[name] = {
                    "questions": int(header[1]), "hit_at_3": float(match[2]),
                    "mrr": float(match[3]), "off_topic_leaks": int(match[4]),
                    "off_topic_count": int(match[5]), "status": match[6],
                }
        if name not in groups:
            raise ValueError(f"Missing {name} scores at the configured threshold")
    if (end[1] == "PASS") != all(g["status"] == "PASS" for g in groups.values()):
        raise ValueError("Inconsistent gate results")
    return {"suite": "retrieval", "threshold": gate, "status": end[1], "groups": groups}


def render(result, log):
    table = "".join(
        f"<tr><th>{name}</th><td>{g['questions']}</td><td>{g['hit_at_3']:.0%}</td>"
        f"<td>{g['mrr']:.2f}</td><td>{g['status']}</td></tr>"
        for name, g in result["groups"].items()
    )
    group = result["groups"]["English"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <title>Disha KB retrieval</title><style>body{{max-width:960px;margin:4% auto;
    padding:0 16px;font:16px/1.5 system-ui;color:#172338}}table{{width:100%;text-align:left}}
    th,td{{padding:8px;border-bottom:1px solid #ddd}}pre{{white-space:pre-wrap}}</style>
    <h1>Disha · Retrieval {result['status']}</h1>
    <p>Local embeddings and reranking with in-memory search. This measures source selection.
    It does not test Oracle search or generated advice.</p>
    <table><tr><th>Language</th><th>Questions</th><th>Hit@3</th><th>MRR</th><th>Result</th></tr>
    {table}</table><p>{group['off_topic_leaks']} of {group['off_topic_count']} unrelated
    questions returned results. This set is shared across both languages.</p>
    <p>Hit@3 measures how often a suitable source appears in the first three passages.
    MRR rewards placing it closer to the top. The KB uses unrounded scores.</p>
    <details open><summary>Thresholds and missed questions</summary><pre>{escape(log)}</pre>
    </details></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-log", type=Path)
    args = parser.parse_args()
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / datetime.now(UTC).strftime("retrieval-%Y%m%dT%H%M%S%fZ")
    if args.from_log:
        log = args.from_log.read_text(encoding="utf-8-sig")
    else:
        kb = HERE.parent / "kb"
        python = kb / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        cmd = [str(python), "-B", "-u", "-X", "utf8", str(kb / "scripts/eval_offline.py")]
        with subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, encoding="utf-8") as proc:
            lines = []
            for line in proc.stdout:
                print(line, end="", flush=True)
                lines.append(line)
            code = proc.wait()
        log = "".join(lines)
        if code not in (0, 1) or not log.strip():
            return 2
    try:
        result = parse(log)
    except ValueError as exc:
        print(exc)
        return 2
    path.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    path.with_suffix(".html").write_text(render(result, log), encoding="utf-8")
    print(path.with_suffix(".html"))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
