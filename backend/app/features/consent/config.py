"""The consent text founders see on first sign-in.

DRAFT wording: Disha must review it before launch (CLAUDE.md rule 7). When the text changes,
change CONSENT_VERSION too: every founder is then asked to accept the new text.
"""

from __future__ import annotations

from app.features.consent.models import ConsentNotice

CONSENT_VERSION = "2026-12-01"

NOTICE = ConsentNotice(
    version=CONSENT_VERSION,
    draft=True,
    storage=(
        "Your businesses, sessions, documents and advice are stored in India, on Oracle Cloud "
        "in Mumbai or Hyderabad. Your sign-in account (name, email and phone) is managed by "
        "Clerk, our sign-in provider, which may store it outside India. You can delete your "
        "businesses or your whole account at any time."
    ),
    disclaimer=(
        "Disha's AI boardroom gives decision support, not legal, tax or investment advice. "
        "Check important decisions with an expert. You can talk to a Disha consultant through "
        "the Personalised Call page."
    ),
    anonymised_use=(
        "Optional: let Disha use your questions, with names, numbers and contact details "
        "removed, to improve the boardroom. You can turn this off at any time."
    ),
)
