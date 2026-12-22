"""Slice rule 1 (root CLAUDE.md): a feature uses another feature only through its service.py."""

import ast
from pathlib import Path

FEATURES = Path(__file__).resolve().parents[1] / "app" / "features"


def test_features_import_each_other_only_through_service() -> None:
    broken = []
    for path in FEATURES.rglob("*.py"):
        own = path.relative_to(FEATURES).parts[0]
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            parts = node.module.split(".")  # app.features.<feature>.<file>
            if parts[:2] != ["app", "features"] or len(parts) < 3 or parts[2] == own:
                continue
            if parts[3:] != ["service"]:
                broken.append(f"{path.relative_to(FEATURES)} imports {node.module}")
    assert broken == []


def test_hard_deletes_live_only_in_the_two_reviewed_files() -> None:
    """K13 and Rule 0: client data is deleted only by the privacy endpoints (whole business) and
    the documents feature (one file), and every DELETE names its business."""
    import re

    allowed = {Path("documents/repository.py"), Path("privacy/repository.py")}
    found = {}
    for path in FEATURES.rglob("*.py"):
        statements = re.findall(r"DELETE\s+FROM[^\"]*", path.read_text("utf-8"), re.IGNORECASE)
        if statements:
            found[path.relative_to(FEATURES)] = statements
    assert set(found) == allowed
    for statements in found.values():
        assert all("business_id = :business_id" in s for s in statements)
