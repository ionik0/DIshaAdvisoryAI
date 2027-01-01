"""Admin-only evaluation operations, mounted by the protected admin router."""

from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi import Path as RoutePath
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, app_settings
from app.core.security import ApiError
from app.features.admin import evaluation_runs as runs, service
from app.features.users.models import CurrentUser

router = APIRouter(prefix="/evaluations")
Admin = Annotated[CurrentUser, Depends(service.require_admin)]
AppSettings = Annotated[Settings, Depends(app_settings)]
RunId = Annotated[str, RoutePath(pattern=r"^[a-f0-9]{32}$")]
CaseId = Annotated[str, RoutePath(pattern=r"^[a-z][a-z0-9_-]{1,79}$")]


class Launch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["offline", "saved", "review", "all"]
    confirm_free_quota: bool = False
    resume: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accepted", "needs_fix"]
    note: str = Field(default="", max_length=1000)


def database(settings):
    if not settings.evaluation_database:
        raise ApiError(503, "eval_disabled", "Evaluation history storage is not configured.")
    return Path(settings.evaluation_database).resolve()


@router.get("/runs")
def list_runs(admin: Admin, settings: AppSettings):
    if not settings.evaluation_database:
        return {"enabled": False, "live": False, "runs": [], "attention": []}
    try:
        path = database(settings)
        history = runs.history(path)
        attention = runs.attention(path)
    except sqlite3.Error:
        raise ApiError(503, "eval_store", "Evaluation history storage is unavailable.") from None
    return {"enabled": True, "live": bool(settings.evaluation_free_groq_key.get_secret_value()),
            "runs": history, "attention": attention}


@router.post("/runs", status_code=202)
def launch(body: Launch, admin: Admin, settings: AppSettings):
    path = database(settings)
    if (body.mode in ("all", "review") or body.resume) and not body.confirm_free_quota:
        raise ApiError(422, "eval_quota", "Confirm shared free quota before starting a live run.")
    try:
        run = runs.start(path, body.mode, admin.user_id, body.resume,
                         settings.evaluation_free_groq_key.get_secret_value())
    except ValueError as exc:
        raise ApiError(409, "eval_unavailable", str(exc)) from None
    except sqlite3.Error:
        raise ApiError(503, "eval_store", "Evaluation history storage is unavailable.") from None
    return {"id": run}


@router.get("/runs/{run}")
def run_cases(run: RunId, admin: Admin, settings: AppSettings):
    return runs.results(database(settings), run)


@router.post("/runs/{run}/stop")
def stop(run: RunId, admin: Admin, settings: AppSettings):
    if not runs.stop(database(settings), run):
        raise ApiError(409, "eval_inactive", "This evaluation is no longer running.")
    return {"ok": True}


@router.get("/runs/{run}/cases/{case_id}")
def case_details(run: RunId, case_id: CaseId, admin: Admin, settings: AppSettings):
    result = runs.detail(database(settings), run, case_id)
    if not result:
        raise ApiError(404, "eval_missing", "This answer is unavailable.")
    return result


@router.post("/runs/{run}/cases/{case_id}")
def save_review(run: RunId, case_id: CaseId, body: Review, admin: Admin, settings: AppSettings):
    if not runs.review(database(settings), run, case_id, body.decision, body.note, admin.user_id):
        raise ApiError(404, "eval_missing", "This answer is unavailable.")
    return {"ok": True}
