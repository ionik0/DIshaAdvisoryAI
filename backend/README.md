# backend

FastAPI API, boardroom orchestrator, agents and Celery workers. Organised in vertical slices:
read the "Code structure" section of the root `CLAUDE.md` first.

Status: features are built one at a time. Built so far: `stages`, `calculators`, DB foundation.

## Build order

One feature at a time; each is tested and approved before the next (CLAUDE.md, "Feature loop").

0. stages (built) -> 1. calculators (built) -> 2. DB foundation (built: core/db.py,
oracle adapter, Alembic) -> 3. users -> 4. consent -> 5. businesses -> 6. sessions -> 7. pricing -> 8. quotas ->
9. agents -> 10. boardroom + verdicts -> 11. memory -> 12. uploads -> 13. voice -> 14. consultant ->
15. privacy

## Commands (run from `backend/`)

```
uv sync                                        # install (Python 3.11+)
uv run pytest                                  # tests (no DB, no keys, no network)
uv run ruff check .                            # lint
uv run uvicorn app.main:app --reload --port 8000

# migrations (additive only; never run a downgrade without approval, CLAUDE.md Rule 0)
uv run alembic -c migrations/alembic.ini --name alpha upgrade head
uv run alembic -c migrations/alembic.ini --name stage upgrade head              # stage1..stage4
uv run alembic -c migrations/alembic.ini --name stage -x db=stage2 upgrade head # one stage DB
uv run alembic -c migrations/alembic.ini --name alpha revision -m "add users"   # new migration
```

If `uv` is not on your PATH, use `python -m uv` instead (for example `python -m uv run pytest`).

Settings come from env vars or `backend/.env` (gitignored): `APP_NAME`, `LOG_LEVEL`, `LOG_JSON`,
`CORS_ORIGINS` (JSON list), and the database settings below. All have safe defaults; a database
whose URL is empty is simply "not configured".

## Built features

### DB foundation (`app/core/db.py`, `app/adapters/oracle/`, `migrations/`)
Code reaches databases only by logical name (rule 12):
```python
from app.core.db import LogicalDB, get_db

async with get_db(LogicalDB.ALPHA).transaction() as conn:   # commit on success, rollback on error
    await conn.execute(...)                                   # SQLAlchemy Core; filter by business_id
```
- One URL per database: `DB_ALPHA_DSN`, `DB_STAGE1_DSN` ... `DB_STAGE4_DSN`, `DB_MAINT_DSN`, format
  `oracle+oracledb://USER:PASSWORD@HOST:1521/?service_name=SERVICE`. Kept secret, never logged.
  `kb` is not here: the backend calls the kb/ service over HTTP.
- Pools: SQLAlchemy async engine + python-oracledb thin mode. `DB_POOL_MIN=3` kept open,
  `DB_POOL_MAX=5` at most, per database (rule 16). Created on first use, closed on shutdown.
- `DB_ADAPTER=oracle` (real) or `fake` (tests; `app/adapters/fake/db.py`).
- `GET /api/health/db`: `ok`, `down` or `not_configured` per database. Never shows hosts.
- `assert_test_dsn(url)`: every test or reset script that writes to a real Oracle DB must call it
  first. It refuses unless the schema ends in `_TEST` and the URL is not a configured database.
- Alembic has two tracks: `alpha`, and `stage` (one set of migrations applied to stage1-stage4).
  Each track keeps its own version table. No tables yet: each feature adds its own migration.
- Tests use the fake only (no Docker yet). Real Oracle is checked later against `*_TEST` schemas.

### stages
The stage -> agents table from docs/BOARD.md, in `app/features/stages/config.py` (the only copy).
- `GET /api/stages`, `GET /api/stages/{id}`: stage ranges, allowed agents, max agents, debate, Deep mode.
- `POST /api/stages/{id}/fit-check`: soft warning when New Business numbers don't fit the stage. Saves nothing.
- `service.check_plan(stage_id, executives, deep)`: the boardroom calls this before running agents (rule 18).

### calculators
All money maths (rule 19). Agents call `service.py` and quote the result; the model never calculates.
Rules are in docs/DECISIONS.md, "Calculator rules".
- `POST /api/calculators/<name>` for: `gross-margin`, `contribution-per-unit`, `burn-rate`, `runway`,
  `break-even-units`, `break-even-revenue`, `cac`, `ltv`, `ltv-to-cac`, `cac-payback`. Saves nothing.
- Every result has the same shape: `name`, `status` (`ok` or `cannot_compute`), `value` (a string such
  as `"2.35"`, or null), `unit`, `formula`, `inputs`, `reason`, `message`.
- "Can't be calculated" is a normal 200 answer with a `reason`. Bad input (negative money, a
  percentage above 100, a missing field) is a 422 error.

```
backend/
  app/
    core/              config, ports.py, container.py, logging, db.py (logical DB names only)
    adapters/          one folder per external service, each with a fake in fake/
      oracle/          python-oracledb pools for alpha, stage1-4, maint
      groq/            LLM calls (gpt-oss-120b, gpt-oss-20b)
      redis/           cache, rolling window, Celery broker
      clerk/           verify Clerk session tokens
      kb_client/       HTTP client for the kb/ service
      tavily/          web search
      firecrawl/       page fetch
      whisper/         Groq Whisper speech to text
      presidio/        PII redaction before LLM and tracing
      object_storage/  OCI Object Storage for uploads
      brevo/           email
      langfuse/        LLM tracing
      fake/            fakes for every adapter, used by tests
    features/
      users/           current user from the Clerk token, our user row in Alpha
                       (Clerk does sign-in and sign-up; no passwords here)
      consent/         first sign-in consent (India storage, disclaimer, anonymised use)
      businesses/      create and list businesses, startup stage, stage fit warning
      stages/          stage -> allowed agents config (served to the frontend)
      sessions/        chats per business, messages, stage DB routing
      boardroom/       Strategist plan, parallel agents, consolidated answer
      agents/          CMO, CFO, Funding Finder, CEO, COO, CCO, Arguers
      calculators/     margin, runway, break-even, CAC, LTV (all numbers come from here)
      verdicts/        Viable / Viable with conditions / Not viable, pivots on request
      memory/          confirmed business facts, rolling window
      pricing/         per-stage plans: price, sessions, Deep credits, Premium (demo values)
      quotas/          per-user limits and Groq rate limiting
      voice/           voice questions (English, Hinglish)
      uploads/         founder documents
      consultant/      Personalised Call requests
      privacy/         DPDP deletion job (only hard-delete path)
  migrations/
    alpha/             Alembic for the Alpha DB
    stage/             Alembic for stage1-stage4 (same schema)
  tests/
    adapters/
    features/<feature>/  mirrors app/features
```

Each feature folder will hold `models.py`, `service.py` (the only entry point for other features),
`repository.py`, and `routes.py` / `tasks.py` when needed.
