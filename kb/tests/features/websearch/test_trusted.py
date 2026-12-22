"""Only HTTPS pages on the trusted list pass; lookalikes never do."""

import pytest

from app.features.websearch.trusted import Trust, trust_of


@pytest.mark.parametrize(("url", "expected"), [
    ("https://www.startupindia.gov.in/content/sih/en/scheme.html",
     (Trust.OFFICIAL, "startupindia.gov.in")),
    ("https://rbi.org.in/Scripts/NotificationUser.aspx", (Trust.OFFICIAL, "rbi.org.in")),
    ("https://inc42.com/buzz/funding", (Trust.MEDIA, "inc42.com")),
    ("https://economictimes.indiatimes.com/tech", (Trust.MEDIA, "economictimes.indiatimes.com")),
])
def test_trusted_sites_pass(url: str, expected: tuple) -> None:
    assert trust_of(url) == expected


@pytest.mark.parametrize("url", [
    "http://www.startupindia.gov.in/",  # not HTTPS
    "https://gst-gov.in/rates",  # lookalike
    "https://rbi.org.in.example.com/",  # trusted name inside another domain
    "https://indiatimes.com/",  # parent of a trusted subdomain
    "https://user:pass@inc42.com/",  # credentials in the URL
    "https://inc42.com:8443/",  # unusual port
    "https://example.com/?u=https://inc42.com",
    "not a url",
])
def test_everything_else_is_dropped(url: str) -> None:
    assert trust_of(url) is None


def test_only_sites_that_forbid_caching_are_not_cached() -> None:
    from app.features.websearch.trusted import may_cache

    assert not may_cache("https://rbi.org.in/Scripts/a.aspx")
    assert not may_cache("https://www.rbi.org.in/a")
    assert may_cache("https://www.startupindia.gov.in/b")
    assert may_cache("https://notrbi.org.in/x")  # a lookalike is not RBI
