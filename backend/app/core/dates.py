"""Date and time helpers used by several features (CLAUDE.md rule 4).

Days are counted in India time: a founder's "today" and daily limits reset at midnight in India.
India has no daylight saving, so a fixed +05:30 offset is always right.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def india_today(now: datetime) -> date:
    """The date in India at the moment `now`."""
    return now.astimezone(IST).date()


def next_india_midnight(now: datetime) -> datetime:
    """The coming midnight in India, when daily limits start again."""
    return datetime.combine(india_today(now) + timedelta(days=1), time(0, 0), tzinfo=IST)


def seconds_until(moment: datetime, now: datetime) -> int:
    """Whole seconds from `now` until `moment`, at least 1 (for a Retry-After header)."""
    return max(1, int((moment - now).total_seconds()))


def utc_whole_seconds(moment: datetime) -> datetime:
    """The moment in UTC without a time zone, in whole seconds: the form stored in Oracle DATE
    columns, so the same moment always compares equal."""
    return moment.astimezone(UTC).replace(tzinfo=None, microsecond=0)
