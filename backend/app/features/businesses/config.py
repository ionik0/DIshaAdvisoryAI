"""Labels for the New Business form's dropdowns. The values themselves are the enums in
models.py; to add an industry, add it to both."""

from __future__ import annotations

from app.features.businesses.models import BusinessSize, FormOptions, Industry, Option

INDUSTRY_LABELS: dict[Industry, str] = {
    Industry.AGRITECH: "Agriculture / Agritech",
    Industry.CONSUMER_BRANDS: "Consumer brands / D2C",
    Industry.EDTECH: "Education / Edtech",
    Industry.FINTECH: "Finance / Fintech",
    Industry.FOOD_BEVERAGE: "Food and beverage",
    Industry.HEALTHTECH: "Health / Healthtech",
    Industry.SAAS_SOFTWARE: "SaaS / Software",
    Industry.SERVICES: "Services",
    Industry.SOCIAL_IMPACT: "Social impact",
    Industry.MANUFACTURING: "Manufacturing",
    Industry.LOGISTICS: "Logistics",
    Industry.TRAVEL_HOSPITALITY: "Travel and hospitality",
    Industry.MEDIA_CONTENT: "Media and content",
    Industry.OTHER: "Other",
}

SIZE_LABELS: dict[BusinessSize, str] = {
    BusinessSize.SOLO: "Solo founder",
    BusinessSize.MICRO: "Micro",
    BusinessSize.SMALL: "Small",
    BusinessSize.MEDIUM: "Medium",
}

# Built once at import (rule 34); the form-options endpoint just returns it.
FORM_OPTIONS = FormOptions(
    industries=[Option(value=k.value, label=v) for k, v in INDUSTRY_LABELS.items()],
    sizes=[Option(value=k.value, label=v) for k, v in SIZE_LABELS.items()],
)
