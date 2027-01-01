"""Group offline test evidence for the admin report."""

from collections import Counter

GROUPS = {
    "specialists": ("backend/tests.features.agents.", "backend/tests.features.calculators."),
    "answers": ("backend/tests.features.boardroom.", "backend/tests.features.verdicts.",
                "backend/scenarios.", "kb/tests.features.ask.", "kb/tests.test_eval_ask."),
    "retrieval": ("kb/tests.features.retrieval.", "kb/tests.test_content.",
                  "kb/tests.test_quality.", "backend/tests.features.knowledge."),
}


def offline_components(rows):
    groups = {name: [] for name in (*GROUPS, "app")}
    for row in rows:
        group = next((name for name, prefixes in GROUPS.items() if row["id"].startswith(prefixes)), "app")
        groups[group].append(row)
    result = {}
    for name, checks in groups.items():
        counts = Counter(row["status"] for row in checks)
        result[name] = {
            "passed": counts["pass"],
            "failed": counts["fail"],
            "skipped": counts["untested"],
            "failed_checks": [row["id"].split("[", 1)[0][:180] for row in checks
                              if row["status"] == "fail"][:12],
        }
    return result
