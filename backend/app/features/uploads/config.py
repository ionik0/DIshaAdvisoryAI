"""Upload limits (ANSWERS 107). The KB adds its own: 25 pages per file, English and Hinglish
only."""

from __future__ import annotations

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB per file, the KB's limit
MAX_BASE64_CHARS = (MAX_FILE_BYTES + 2) // 3 * 4  # 13,981,016
MAX_FILES_PER_BUSINESS = 20  # files being read or stored; refused or failed ones don't count
MAX_UPLOADS_PER_DAY = 10  # per founder, India time
MAX_LISTED = 50  # rows the list returns, refused and failed ones included
# A file still "reading" after this long was cut off (for example by a restart): it is marked
# failed so the founder can remove it and upload again. The KB takes about 2 minutes at most.
STUCK_AFTER_S = 10 * 60
MAX_READING_AT_ONCE = 2  # files read by the KB at the same time, to spare its small server
MAX_FLAGGED_LINES = 10
MAX_FLAGGED_LINE_CHARS = 300
MAX_FLAGGED_JSON_CHARS = 4000  # the column holds 4,000 bytes; the JSON is ASCII only
