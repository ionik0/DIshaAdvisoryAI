"""Billing settings: how long a payment page stays open, and how autopay behaves."""

from __future__ import annotations

from datetime import timedelta

# How long the payment page works. Razorpay needs at least 15 minutes.
LINK_LIFETIME = timedelta(minutes=30)
# Pressing Buy again gives the same page back while it has at least this long left, so a double
# click or a second tab can't lead to paying twice.
LINK_REUSE_MIN_LEFT = timedelta(minutes=5)

COLLEGE_CODE_PATTERN = r"^[A-Z0-9-]{2,20}$"

# Most months one autopay permission can charge (10 years). The founder can stop it at any time.
AUTOPAY_MONTHS = 120
# When a month ends, Razorpay charges the next one and retries a failed charge for 3 days. The
# founder keeps their plan (with no new sessions) for this long while that happens.
AUTOPAY_GRACE = timedelta(days=4)
