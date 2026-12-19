"""The trusted-site list (DRAFT until approved) and the identity checks on every result URL.

Official sites: one source is enough. Trusted media: two different sites must agree, or the
result is labelled as single-source. Anything else is dropped. A domain matches itself and its
subdomains only, so lookalikes such as gst-gov.in or rbi.org.in.example.com never match.
"""

from __future__ import annotations

from enum import StrEnum
from urllib.parse import urlsplit


class Trust(StrEnum):
    OFFICIAL = "official"
    MEDIA = "media"


OFFICIAL = (
    "gov.in",  # every Indian government site: startupindia, mca, gst, sebi, msme, dpiit, pib...
    "nic.in",  # National Informatics Centre hosts many government services
    "rbi.org.in",
    "nabard.org",
    "sidbi.in",
)

MEDIA = (
    "inc42.com",
    "yourstory.com",
    "entrackr.com",
    "economictimes.indiatimes.com",
    "livemint.com",
    "business-standard.com",
    "thehindubusinessline.com",
    "moneycontrol.com",
    "financialexpress.com",
    "vccircle.com",
)

DOMAINS = OFFICIAL + MEDIA


def trust_of(url: str) -> tuple[Trust, str] | None:
    """(trust level, site) for a trusted HTTPS URL, else None.

    Plain HTTP, user:password@host, ports and any host not on the list are refused.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme != "https" or parts.username or parts.password or parts.port:
        return None
    for domains, trust in ((OFFICIAL, Trust.OFFICIAL), (MEDIA, Trust.MEDIA)):
        for domain in domains:
            if host == domain or host.endswith("." + domain):
                return trust, host.removeprefix("www.")
    return None
