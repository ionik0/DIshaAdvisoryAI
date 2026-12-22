"""Privacy settings (docs/ANSWERS.md, rows 76-78)."""

from __future__ import annotations

# Deleted businesses and accounts are hidden at once and removed for good after this many days.
# Until then Disha can restore them on request (python -m app.features.privacy.purge restore-...).
GRACE_DAYS = 30

# Most businesses and most accounts one run of the deletion job handles, so one run can't run
# for hours or hold the database. The rest wait for the next run.
MAX_PER_RUN = 100

# Most businesses one account can have that the job reads at once (the API allows 20).
MAX_BUSINESSES_PER_ACCOUNT = 1000

# Deletion records "reapply" reads from the Maint DB at once; it reads them all, page by page.
REAPPLY_PAGE = 500

# Typed by the founder to confirm deleting their account.
ACCOUNT_CONFIRM_WORD = "DELETE"
