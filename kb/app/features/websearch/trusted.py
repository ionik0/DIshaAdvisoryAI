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

# Sites whose terms forbid caching their content (checked 2026-12-21, ANSWERS 111): their
# results are shown once with the link and never kept, not even for the 24-hour cache.
# rbi.org.in: "caching and links to ... this Web Site or any of the contents are prohibited".
NO_CACHE = ("rbi.org.in",)


def _matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def may_cache(url: str) -> bool:
    """False for a page whose site forbids caching (NO_CACHE)."""
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return not _matches(host, NO_CACHE)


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
        if _matches(host, domains):
            return trust, host.removeprefix("www.")
    return None
