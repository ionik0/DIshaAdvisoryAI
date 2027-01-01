"""Run the same zero-API checks locally and in Actions. Use the backend interpreter."""

import json
import os
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime

from component_checks import offline_components
from quality import CATALOG, OUTPUTS, assess
from run import HERE, REPORTS


def summary(report, revision):
    totals = Counter(row["status"] for row in report["checks"])
    cases = [assess(case, OUTPUTS) for case in CATALOG.values()]
    return {
        "generated": datetime.now(UTC).isoformat(),
        "revision": revision,
        "passed": totals["pass"],
        "failed": totals["fail"],
        "skipped": totals["untested"],
        "incomplete": bool(report["errors"] or not report["checks"]),
        "components": offline_components(report["checks"]),
        "cases": [{k: row[k] for k in ("id", "status", "source")} for row in cases],
    }


def main():
    for name in ("test_report.py", "test_quality_checks.py"):
        subprocess.run([sys.executable, "-B", str(HERE / name)], check=True, cwd=HERE)
    REPORTS.mkdir(exist_ok=True)
    target = REPORTS / "admin.json"
    temp = REPORTS / f"checks-{os.getpid()}.json"
    run = subprocess.run(
        [sys.executable, "-B", str(HERE / "run.py"), "--ci", "--summary-input", str(temp)],
        check=False, cwd=HERE,
    )
    if not temp.exists():
        return 2
    revision = os.environ.get("GITHUB_SHA", "local")
    data = summary(json.loads(temp.read_text(encoding="utf-8")), revision)
    staging = temp.with_suffix(".tmp")
    staging.write_text(json.dumps(data, indent=2), encoding="utf-8")
    staging.replace(target)
    temp.unlink()
    line = (f"Offline checks — {data['passed']} passed, {data['failed']} failed, "
            f"{data['skipped']} skipped. Live inference and retrieval excluded.")
    print(line)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            output.write(f"## Disha evaluations\n\n{line}\n")
    return run.returncode or int(data["incomplete"])


if __name__ == "__main__":
    sys.exit(main())
