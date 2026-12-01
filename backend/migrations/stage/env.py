"""Alembic environment for the four stage databases (same schema, CLAUDE.md rule 14).

Name the database each time, so a command can never hit the wrong one:
    uv run alembic --name stage -x db=stage1 upgrade head
Run it once for each of stage1, stage2, stage3 and stage4. See migrations/runner.py.
"""

from alembic import context

from migrations.runner import run_migrations

STAGE_DBS = ("stage1", "stage2", "stage3", "stage4")

db_name = context.get_x_argument(as_dictionary=True).get("db", "")
if not context.is_offline_mode() and db_name not in STAGE_DBS:
    raise SystemExit("Name the stage database: -x db=stage1 (or stage2, stage3, stage4).")

run_migrations(db_name)
