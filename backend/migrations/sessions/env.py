"""Alembic environment for the sessions database (session messages). See migrations/runner.py.

    uv run alembic --name sessions upgrade head

If more sessions DBs are added later (CLAUDE.md rule 14), they share this schema.
"""

from migrations.runner import run_migrations

run_migrations("sessions")
