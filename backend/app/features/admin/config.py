"""Admin dashboard limits (ANSWERS 119-126)."""

from __future__ import annotations

PAGE_SIZE = 20  # founders per page of the list (also the most users.founders_by_id takes)
MAX_OFFSET = 10_000  # how far the list can be paged
MAX_ACTIVITY_SHOWN = 50  # newest entries of the activity log
# Search text: letters, digits, spaces and the characters found in names and emails.
SEARCH_PATTERN = r"^[\w @.+'\-]{1,100}$"
