"""How long a model adapter waits before trying again (Groq and Bedrock, CLAUDE.md rule 29)."""

from __future__ import annotations

import math

MAX_WAIT_S = 30.0  # never sleep longer than this between retries


def retry_wait_s(retry_after: str | None, attempt: int) -> float:
    """Seconds to wait before the next try: the provider's `retry-after` when it is a number,
    else 1, 2, 4, ... seconds by attempt; always from 0 to MAX_WAIT_S. The header is untrusted."""
    backoff = 2.0**attempt
    try:
        wait = backoff if retry_after is None else float(retry_after)
    except ValueError:
        wait = backoff
    if math.isnan(wait):  # "nan" reads as a float, but min() and max() can't compare it
        wait = backoff
    return min(max(wait, 0.0), MAX_WAIT_S)
