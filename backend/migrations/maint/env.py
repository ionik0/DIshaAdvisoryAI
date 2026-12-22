"""Alembic environment for the Maintenance database. See migrations/runner.py.

    uv run alembic --name maint upgrade head

It holds records that must survive a restore of Alpha from a backup, such as the deletion
records of the privacy feature (the KB's backup notes in kb/CLAUDE.md ask for these).
"""

from migrations.runner import run_migrations

run_migrations("maint")
