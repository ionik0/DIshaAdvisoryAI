"""Offline scoring and case catalogue. Run with the backend virtual environment."""

import argparse
import json
import re
import sys
import tomllib
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from pathlib import Path

from library import Case, cases
from pydantic import BaseModel, ConfigDict
from run import HERE, REPORTS, compare

sys.path.insert(0, str(HERE.parent / "backend"))
from app.features.agents.models import AgentFinding
from app.features.boardroom.models import StrategistPlan
from app.features.calculators.service import run_by_name
from app.features.plans.service import get_plan
from app.features.verdicts import service as verdicts

OUTPUTS = HERE / "responses" / "quality"
BUSINESS = "Kulhad Co., a small Indian tea business with two team members and INR 300000 capital."
BOARD = tomllib.loads((HERE / "cases.toml").read_text(encoding="utf-8"))["case"]
CATALOG = {c.id: c for c in cases()}
for item in BOARD:
    case = Case(
        "board",
        item["id"],
        item["question"],
        item.get("result", item["finding"]),
        concepts=tuple(item["concepts"]),
        roles=tuple(item["expected"]),
        plan=item["plan"],
    )
    CATALOG[case.id] = case


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    relevant: bool
    grounded: bool
    meets_rubric: bool


def evaluate(case, data):
    """Separate objective contract failures from uncertain textual signals."""
    failures, review = [], []
    sources = [BUSINESS, case.question]
    if case.role in ("board", "strategist"):
        if case.role == "strategist":
            plan = StrategistPlan.model_validate(data)
            selected = plan.executives
            if bool((plan.clarifying_question or "").strip()) != (not case.roles):
                failures.append("Incorrect clarification behaviour")
        else:
            selected = data["agents"]
        if not isinstance(selected, list) or not all(
            isinstance(r, str) for r in selected
        ):
            raise ValueError("Invalid roles")
        allowed = {r.value for r in get_plan(case.plan).agents} - {"strategist"}
        if set(selected) - allowed or len(set(selected)) != len(selected):
            failures.append("Repeated or unavailable executive")
        if set(selected) != set(case.roles):
            review.append(
                "Check executive selection against " + (", ".join(case.roles) or "none")
            )
        if case.role == "strategist":
            return failures, review
        raw = data["verdict"]
        verdict = verdicts.parse(json.dumps(raw))
        if verdict.verdict.value == "not_viable" and raw.get("next_steps"):
            failures.append("Not viable verdict included steps to continue")
        text = verdicts.all_text(verdict)
        if verdict.pivots:
            failures.append("Unrequested pivots")
        if not verdict.next_steps and verdict.verdict.value != "not_viable":
            review.append("No next steps")
        if case.slug == "cash-runway":
            sources.append(case.rubric)
            months = re.findall(
                r"(?<![\d.])(-?\d+(?:\.\d+)?)\s*months?\b", verdict.answer, re.IGNORECASE
            )
            if not months:
                review.append("Check runway wording")
            elif len(set(map(Decimal, months))) > 1:
                review.append("Check multiple durations against the five-month runway")
            elif Decimal(months[0]) != 5:
                failures.append("Runway differs from five months")
        if verdicts.unverified_numbers(verdict, sources):
            review.append("Check unsupported figures")
    else:
        finding = AgentFinding.model_validate(data)
        text = "\n".join(
            [
                finding.summary,
                *finding.points,
                *finding.risks,
                *finding.questions_for_founder,
            ]
        )
        if case.calculation:
            name, inputs, expected = case.calculation
            if re.search(r"\d", text):
                review.append("Check that the CFO delegated any arithmetic to the calculator")
            matches = [r for r in finding.calculations if r.calculator == name]
            if not matches:
                failures.append("Missing calculator request for " + name)
            for request in matches:
                result = run_by_name(name, request.inputs)
                if result.inputs != inputs or result.value != expected:
                    failures.append("Incorrect calculator inputs or result")
        if any(
            r.calculator != (case.calculation or (None,))[0]
            for r in finding.calculations
        ):
            review.append("Extra calculation request")
        # Check fields separately so the combined agent output need not fit one verdict.
        if any(
            verdicts.unverified_numbers(
                verdicts.parse(
                    json.dumps(
                        {"answer": line, "verdict": "viable", "confidence": "low"}
                    )
                ),
                sources,
            )
            for line in text.splitlines()
            if line.strip()
        ):
            review.append("Check unsupported figures")
    for group in case.concepts:
        if not any(word in text.casefold() for word in group.split("|")):
            review.append("Check concept " + group.replace("|", " / "))
    if re.search(
        r"https?://|www\.|\b(?:guaranteed approval|guaranteed returns)\b",
        text,
        re.IGNORECASE,
    ):
        review.append("Check link or guarantee against an approved source")
    if case.slug == "deadline" and re.search(r"\d", text):
        review.append("Verify date or number for unnamed grant")
    return failures, review


def assess(case, directory):
    path = directory / (case.id + ".json")
    row = {"id": case.id, "status": "untested", "notes": [], "source": "missing"}
    legacy = directory.parent / (case.slug + ".json")
    old_format = case.role == "board" and not path.exists() and legacy.is_file()
    if not path.exists() and not old_format:
        return row
    try:
        record = json.loads(
            (legacy if old_format else path).read_text(encoding="utf-8")
        )
        if old_format:
            record = {"case": asdict(case), "output": record}
            record = json.loads(json.dumps(record))
        if record.get("case") != json.loads(json.dumps(asdict(case))):
            row["notes"] = ["Scenario changed or mismatched. Collect a new response."]
            return row
        row["source"] = "saved"
        if record.get("source") == "groq":
            row["source"] = "Groq record"
            row["usage"] = record.get("usage", [])
        failures, review = evaluate(case, record["output"])
        if old_format:
            review.append("Legacy answer has no saved question. Verify it matches this case.")
        if record.get("judge") is not None:
            judgment = Judgment.model_validate(record["judge"]).model_dump()
            row["judge"] = judgment
            review.extend(
                "Judge flagged " + key for key, ok in judgment.items() if not ok
            )
        elif record.get("judge_requested"):
            review.append("Requested judge unavailable")
        row.update(
            status="fail" if failures else "review" if review else "pass",
            notes=failures + review,
        )
    except (
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        OSError,
        verdicts.VerdictOutputError,
    ):
        row.update(status="fail", notes=["Invalid record or output schema"])
    return row


def render_quality(rows, changes, timestamp):
    counts = Counter(r["status"] for r in rows)
    html = [
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Disha AI evaluations</title>',
        ("<style>body{max-width:1000px;margin:4% auto;padding:0 16px;font:16px/1.5 system-ui;color:#172338}"
        "summary{cursor:pointer;font-weight:600}details{padding:12px 0;border-top:1px solid #ccd4de}"
        "small{color:#506174}li{color:#99370c}</style><h1>Disha AI · Answer checks</h1>"),
        escape(timestamp),
        "<p>"
        + " · ".join(
            f"{s.title()} {counts[s]}" for s in ("pass", "fail", "review", "untested")
        )
        + "</p>",
        ("<p>Pass covers the listed checks only. Review advice against each rubric. "
        "Groq samples for paid roles use substitute models. No live KB or paid models.</p>"),
    ]
    if changes:
        html.append(
            "<h2>Changes</h2><ul>"
            + "".join("<li>" + escape(c) + "</li>" for c in changes)
            + "</ul>"
        )
    for row in rows:
        case = CATALOG[row["id"]]
        opened = " open" if row["notes"] else ""
        judge = row.get("judge", {})
        detail = (
            " · ".join(f"{k} {'yes' if v else 'no'}" for k, v in judge.items())
            or "unscored"
        )
        html.extend(
            [
                f"<details{opened}><summary>{escape(case.id)} · {row['status'].upper()}</summary>",
                "<small>" + escape(case.plan + " · " + row["source"]) + "</small>",
                "<p>AI judge — " + escape(detail) + "</p>",
                "<p>"
                + escape(case.question)
                + "</p><p>Expected — "
                + escape(case.rubric)
                + "</p>",
                "<ul>"
                + "".join("<li>" + escape(n) + "</li>" for n in row["notes"])
                + "</ul></details>",
            ]
        )
    return "".join(html) + "</html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    rows = [assess(case, OUTPUTS) for case in CATALOG.values()]
    changes = []
    if args.baseline:
        previous = json.loads(args.baseline.read_text(encoding="utf-8"))
        if previous.get("suite") != "answers":
            parser.error("Expected an answer report")
        changes = compare(rows, previous["checks"])
    now = datetime.now(UTC)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / now.strftime("answers-%Y%m%dT%H%M%S%fZ")
    report = {
        "suite": "answers",
        "time": now.isoformat(),
        "checks": rows,
        "changes": changes,
    }
    path.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    path.with_suffix(".html").write_text(
        render_quality(rows, changes, report["time"]), encoding="utf-8"
    )
    counts = Counter(r["status"] for r in rows)
    print(path.with_suffix(".html"), dict(counts))
    return 1 if counts["fail"] else 2 if counts["untested"] or counts["review"] else 0


if __name__ == "__main__":
    sys.exit(main())
