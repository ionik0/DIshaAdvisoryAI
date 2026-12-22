"""Fixed vocabularies every KB row is tagged with. Built once at import; looked up in sets.

Industries, plans, business sizes and agent roles mirror the backend exactly
(backend/app/features/businesses and plans), so the backend can pass its values through unchanged.
"""

from __future__ import annotations

from enum import StrEnum


class Industry(StrEnum):
    AGRITECH = "agritech"
    CONSUMER_BRANDS = "consumer-brands"
    EDTECH = "edtech"
    FINTECH = "fintech"
    FOOD_BEVERAGE = "food-beverage"
    HEALTHTECH = "healthtech"
    SAAS_SOFTWARE = "saas-software"
    SERVICES = "services"
    SOCIAL_IMPACT = "social-impact"
    MANUFACTURING = "manufacturing"
    LOGISTICS = "logistics"
    TRAVEL_HOSPITALITY = "travel-hospitality"
    MEDIA_CONTENT = "media-content"
    OTHER = "other"


class Plan(StrEnum):
    """dev01's plan IDs exactly as the backend sends them (backend/app/features/plans, changed to
    Disha_plan2 on 2026-12-18: Growth replaced Pro pack)."""

    FREE = "free"
    STARTER = "starter"
    GROWTH = "growth"
    PRO_MONTHLY = "pro_monthly"
    PRO_YEARLY = "pro_yearly"


class BusinessSize(StrEnum):
    SOLO = "solo"
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"


class AgentRole(StrEnum):
    CMO = "cmo"
    CFO = "cfo"
    FUNDING_FINDER = "funding_finder"
    CEO = "ceo"
    COO = "coo"
    CCO = "cco"


class TagType(StrEnum):
    """The <Type> part of a source tag [<Type>: <Source name>, <date>]."""

    BENCHMARK = "Benchmark figures"
    CASE_STUDIES = "Case Studies"
    DISHA_METHOD = "Disha Method"
    FOUNDER_EXPERIENCES = "Founder Experiences"
    GOVERNMENT_SCHEMES = "Government Schemes"
    COMPLIANCE = "Compliance"
    MARKET_DATA = "Market Data"
    FAQ = "FAQ"
    ILLUSTRATIVE_SCENARIO = "Illustrative Scenario"
    RESOURCES = "Resources"
    ABOUT_DISHA = "About Disha"
    YOUR_DOCUMENTS = "Your Documents"
    WEB = "Web"


class Collection(StrEnum):
    PLAYBOOKS = "playbooks"
    MAP_TEMPLATE = "map_template"
    FAQ = "faq"
    SCENARIOS = "scenarios"
    CASE_STUDIES = "case_studies"
    FOUNDER_STORIES = "founder_stories"
    RESOURCES = "resources"
    TEMPLATES = "templates"
    ABOUT = "about"  # who Disha is, its programmes and the AI assistant
    DATASETS = "datasets"  # Phase 1 and 2 sources
    UPLOADS = "uploads"  # a founder's own documents, private to their business


COLLECTION_TAG: dict[Collection, TagType | None] = {
    Collection.PLAYBOOKS: TagType.DISHA_METHOD,
    Collection.MAP_TEMPLATE: TagType.DISHA_METHOD,
    Collection.TEMPLATES: TagType.DISHA_METHOD,
    Collection.FAQ: TagType.FAQ,
    Collection.SCENARIOS: TagType.ILLUSTRATIVE_SCENARIO,
    Collection.CASE_STUDIES: TagType.CASE_STUDIES,
    Collection.FOUNDER_STORIES: TagType.FOUNDER_EXPERIENCES,
    Collection.RESOURCES: TagType.RESOURCES,
    Collection.ABOUT: TagType.ABOUT_DISHA,
    Collection.DATASETS: None,  # datasets use their source's tag type
    Collection.UPLOADS: TagType.YOUR_DOCUMENTS,
}
"""Tag type shown for each collection, so scenarios can never be shown as case studies."""


class Refresh(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"  # tables published about once a year (data.gov.in)
    ON_UPDATE = "on_update"  # Disha content: when the consulting team updates it


# Units a benchmark may use. Money is a currency code; the benchmark's year says which year.
CURRENCIES = frozenset({"INR", "USD", "EUR", "GBP"})
UNITS = CURRENCIES | frozenset({"percent", "ratio", "multiple", "count", "months", "days"})

# Cities a passage may be tagged with (most content has none). Lower-case, one spelling each.
CITIES = frozenset({
    "mumbai", "delhi", "bengaluru", "hyderabad", "chennai", "kolkata", "pune", "ahmedabad",
    "jaipur", "lucknow", "kochi", "chandigarh", "indore", "bhubaneswar", "coimbatore", "nagpur",
    "surat", "visakhapatnam", "noida", "gurugram",
})

# ISO 3166-1 alpha-2 country codes.
_ISO_CODES = (
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI "
    "BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN "
    "CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK "
    "FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM "
    "HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN "
    "KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK "
    "ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP "
    "NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW "
    "SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF "
    "TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI "
    "VN VU WF WS YE YT ZA ZM ZW"
)
COUNTRIES = frozenset(_ISO_CODES.split())
GLOBAL = "GLOBAL"
"""Geography for figures that are not about one country."""
