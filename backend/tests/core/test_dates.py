"""India days and database moments (app/core/dates.py)."""

from datetime import UTC, date, datetime

from app.core.dates import IST, india_today, next_india_midnight, seconds_until, utc_whole_seconds


def test_india_today_is_already_tomorrow_late_in_the_utc_evening():
    assert india_today(datetime(2026, 12, 26, 18, 31, tzinfo=UTC)) == date(2026, 12, 27)
    assert india_today(datetime(2026, 12, 26, 18, 29, tzinfo=UTC)) == date(2026, 12, 26)


def test_next_india_midnight():
    now = datetime(2026, 12, 27, 3, 0, tzinfo=UTC)  # 08:30 in India
    assert next_india_midnight(now) == datetime(2026, 12, 28, 0, 0, tzinfo=IST)


def test_seconds_until_is_whole_and_at_least_one():
    now = datetime(2026, 12, 27, 3, 0, tzinfo=UTC)
    assert seconds_until(datetime(2026, 12, 27, 3, 1, 30, 900_000, tzinfo=UTC), now) == 90
    assert seconds_until(now, now) == 1  # never 0, even when the moment has passed


def test_utc_whole_seconds_drops_the_zone_and_the_fraction():
    india = datetime(2026, 12, 27, 8, 30, 15, 123_456, tzinfo=IST)
    assert utc_whole_seconds(india) == datetime(2026, 12, 27, 3, 0, 15)
