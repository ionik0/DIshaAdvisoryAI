"""The wait between retries of a model call (app/core/retry.py). The header is untrusted."""

import pytest

from app.core.retry import MAX_WAIT_S, retry_wait_s


def test_no_header_backs_off_by_attempt():
    assert [retry_wait_s(None, attempt) for attempt in range(3)] == [1.0, 2.0, 4.0]


def test_the_providers_wait_is_used():
    assert retry_wait_s("3", 0) == 3.0


@pytest.mark.parametrize(("header", "expected"), [
    ("3600", MAX_WAIT_S),  # capped
    ("-5", 0.0),  # never negative
    ("soon", 2.0),  # unreadable: back off instead (attempt 1)
    ("nan", 2.0),  # a float, but not a wait
    ("inf", MAX_WAIT_S),
])
def test_bad_or_large_headers_stay_in_range(header, expected):
    assert retry_wait_s(header, 1) == expected


def test_backoff_is_capped_too():
    assert retry_wait_s(None, 10) == MAX_WAIT_S
