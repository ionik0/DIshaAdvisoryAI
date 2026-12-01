"""HTTP endpoints for the calculators. Each one only calculates; nothing is saved.

A result that can't be calculated is still a normal answer (200) with status "cannot_compute".
The endpoints are ``async def`` because the maths takes microseconds and does no I/O: they run
straight on the event loop instead of hopping to a worker thread.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.features.calculators import service
from app.features.calculators.service import (
    BreakEvenInput,
    BurnInput,
    CacInput,
    CacPaybackInput,
    CalcResult,
    GrossMarginInput,
    LtvCacInput,
    LtvInput,
    RunwayInput,
    UnitPriceInput,
)

router = APIRouter(prefix="/calculators", tags=["calculators"])


@router.post("/gross-margin")
async def gross_margin(data: GrossMarginInput) -> CalcResult:
    """Gross margin %: (revenue - cost of goods) / revenue * 100."""
    return service.gross_margin(data)


@router.post("/contribution-per-unit")
async def contribution_per_unit(data: UnitPriceInput) -> CalcResult:
    """What one unit adds towards fixed costs: price - variable cost."""
    return service.contribution_per_unit(data)


@router.post("/burn-rate")
async def burn_rate(data: BurnInput) -> CalcResult:
    """Cash lost per month: expenses - revenue, never below 0."""
    return service.burn_rate(data)


@router.post("/runway")
async def runway(data: RunwayInput) -> CalcResult:
    """Months until cash runs out: cash / burn rate."""
    return service.runway(data)


@router.post("/break-even-units")
async def break_even_units(data: BreakEvenInput) -> CalcResult:
    """Units per month to cover fixed costs, rounded up."""
    return service.break_even_units(data)


@router.post("/break-even-revenue")
async def break_even_revenue(data: BreakEvenInput) -> CalcResult:
    """Revenue per month at break-even: break-even units * price."""
    return service.break_even_revenue(data)


@router.post("/cac")
async def cac(data: CacInput) -> CalcResult:
    """Customer acquisition cost: spend / new customers."""
    return service.cac(data)


@router.post("/ltv")
async def ltv(data: LtvInput) -> CalcResult:
    """Lifetime value: revenue per customer * gross margin % / churn %."""
    return service.ltv(data)


@router.post("/ltv-to-cac")
async def ltv_to_cac(data: LtvCacInput) -> CalcResult:
    """LTV / CAC."""
    return service.ltv_to_cac(data)


@router.post("/cac-payback")
async def cac_payback(data: CacPaybackInput) -> CalcResult:
    """Months to earn back CAC: CAC / monthly gross margin per customer."""
    return service.cac_payback(data)
