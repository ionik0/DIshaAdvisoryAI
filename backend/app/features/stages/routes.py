"""HTTP endpoints for stages. The frontend reads the stage table from here (slice rule 6)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.features.stages import service
from app.features.stages.service import FitInput, FitResult, Stage

router = APIRouter(prefix="/stages", tags=["stages"])


def _stage_or_404(stage_id: int) -> Stage:
    try:
        return service.get_stage(stage_id)
    except service.UnknownStageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("")
def list_stages() -> list[Stage]:
    """All four stages with their ranges and allowed agents."""
    return list(service.list_stages())


@router.get("/{stage_id}")
def get_stage(stage_id: int) -> Stage:
    """One stage."""
    return _stage_or_404(stage_id)


@router.post("/{stage_id}/fit-check")
def fit_check(stage_id: int, numbers: FitInput) -> FitResult:
    """Soft warning for the New Business form. Saves nothing."""
    _stage_or_404(stage_id)
    return service.check_fit(stage_id, numbers)
