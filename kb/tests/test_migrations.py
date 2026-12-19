"""The migration prints valid-looking SQL offline and never drops anything (Rule 0)."""

import re
import subprocess
import sys
from pathlib import Path


def test_migration_sql_is_additive_only() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        capture_output=True, text=True, check=True,
    )
    sql = result.stdout.upper()
    assert "CREATE TABLE KB_CHUNKS" in sql
    assert "VECTOR(1024, FLOAT32)" in sql
    assert "GRANT SELECT ON KB_CHUNKS TO KB_READ_ROLE" in sql
    for forbidden in ("DROP ", "TRUNCATE", "REPLACE", "DOWNGRADE"):
        assert forbidden not in sql
    # DELETE is granted only to the write role, only on the two tables the DPDP job empties.
    deletes = set(re.findall(r"GRANT [A-Z, ]*DELETE ON (\w+) TO (\w+)", sql))
    assert deletes == {("KB_CHUNKS", "KB_WRITE_ROLE"), ("KB_FEEDBACK", "KB_WRITE_ROLE")}


def test_the_privacy_lock_covers_both_private_tables() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        capture_output=True, text=True, check=True,
    )
    sql = " ".join(result.stdout.upper().split())
    assert "ALTER TABLE KB_CHUNKS ADD (HIDDEN_AT TIMESTAMP)" in sql
    for table in ("KB_CHUNKS", "KB_FEEDBACK"):
        assert f"OBJECT_NAME => '{table}'" in sql
    assert sql.count("STATEMENT_TYPES => 'SELECT, INSERT, UPDATE, DELETE'") == 2
    assert sql.count("UPDATE_CHECK => TRUE") == 2
    assert "CLIENT_IDENTIFIER" in sql


def test_every_status_the_code_sets_is_allowed_by_the_table() -> None:
    migration = next(Path("migrations/versions").glob("*_0001_kb_tables.py")).read_text("utf-8")
    allowed = set(re.findall(r"'(\w+)'", migration.split("CHECK (status IN")[1].split(")")[0]))
    code = Path("app/features/ingestion/repository.py").read_text("utf-8")
    used = set(re.findall(r"SET status = '(\w+)'", code))
    assert used
    assert used <= allowed
