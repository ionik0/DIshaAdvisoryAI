# backend

FastAPI API, boardroom orchestrator, agents and Celery workers. Organised in vertical slices:
read the "Code structure" section of the root `CLAUDE.md` first.

Status: features are built one at a time. Built so far: `stages`, `calculators`, the security
baseline in `app/core/` (see docs/SECURITY_UPDATES.md), the DB foundation, `users`
(Clerk sign-in; every endpoint except `/api/health` needs it), `consent`, `businesses` and
`sessions`.

**Stages are being replaced by plans** (docs/DECISIONS.md, 2026-12-03). The `stages` feature, the stage
columns in `businesses` and `chats`, and the `stage1`-`stage4` databases described below are still in the
code until the plans change (next step) is built.

## Build order

One feature at a time; each is tested and approved before the next (CLAUDE.md, "Feature loop").

Built: 0. stages (to be replaced) -> 1. calculators -> 2. DB foundation -> 3. users -> 4. consent ->
5. businesses -> 6. sessions.

Next: 7. **plans** (replaces `stages`: plan catalogue served by API; businesses lose the stage; one
`sessions` DB; the never-run migrations rewritten) -> 8. quotas (plan sessions, tokens, fair-use limits;
Redis) -> 9. agents -> 10. boardroom + verdicts -> 11. memory -> 12. uploads -> 13. voice ->
14. consultant (calls per plan) -> 15. privacy. Later: billing (Topmate purchases), team seats.

## Commands (run from `backend/`)

```
uv sync                                        # install (Python 3.11+)
uv run pytest                                  # tests (no DB, no keys, no network)
uv run ruff check .                            # lint, including security checks

$env:APP_ENV = "development"                   # once per terminal: turns on /docs
uv run uvicorn app.main:app --reload --port 8000

uv run alembic --name alpha upgrade head --sql  # print migration SQL, no database needed
uv run alembic --name alpha upgrade head        # apply migrations to Alpha (needs DB_ALPHA_*)
uv run alembic --name alpha revision -m "..."   # start a new migration file
uv run alembic --name stage -x db=stage1 upgrade head   # one stage DB; repeat for stage2-4
```

If `uv` is not on your PATH, use `python -m uv` instead (for example `python -m uv run pytest`).
Alembic reads the app settings, so locally it also needs `APP_ENV=development` (production
refuses to load without the Clerk settings).
Instead of setting `APP_ENV` in each terminal, you can put `APP_ENV=development` in `backend/.env`.

## Settings

From env vars or `backend/.env` (gitignored). With none set, the app runs as production.

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `production` | `development` turns on `/docs` and readable logs, and turns off HSTS |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `CORS_ORIGINS` | `[]` | Websites allowed to call the API, as a JSON list. Production accepts `https://` only |
| `MAX_BODY_BYTES` | `65536` | Largest request body (64 KB) |
| `DB_<NAME>_DSN`, `DB_<NAME>_USER`, `DB_<NAME>_PASSWORD` | empty | One set per logical database: `ALPHA`, `STAGE1`-`STAGE4`, `MAINT`. DSN is an Oracle connect string such as `dbhost:1521/FREEPDB1`. Empty DSN means not set up here |
| `CLERK_JWT_KEY` | empty | Clerk's PEM public key (dashboard, API keys, "Show JWT public key"). Required in production |
| `CLERK_ISSUER` | empty | Clerk Frontend API URL (`https://...`), checked against the token's `iss`. Required in production |
| `CLERK_AUTHORIZED_PARTIES` | `[]` | Frontend origins as a JSON list, checked against the token's `azp`, for example `["https://disha-advisory-vert.vercel.app"]`. Production accepts `https://` only |
| `MAX_BUSINESSES_PER_USER` | `20` | Most businesses one founder may have (also the list page size) |
| `MAX_SESSIONS_PER_BUSINESS` | `1000` | Most sessions one business may have |
| `DB_POOL_MAX` | `4` | Connections per database (1 to 5) |
| `DB_TIMEOUT_S` | `5` | Seconds to connect, or to wait for a free connection |
| `DB_CALL_TIMEOUT_S` | `10` | Seconds one query may take |

Tests never read the `DB_*` values above (they are blanked in `tests/conftest.py`). The optional
live test reads `DB_TEST_DSN`, `DB_TEST_USER` and `DB_TEST_PASSWORD`, and refuses any user whose
name doesn't end in `_TEST`.

## Security baseline (all endpoints)

Every endpoint needs a signed-in user except `GET /api/health` (see "users" below).
`app/core/security.py` checks every request: body size limit (413/411), request ID in `X-Request-ID`,
security headers, clean 500 errors, and a request log without personal data. Request bodies extend
`InputModel` (`app/core/models.py`), so unknown fields get a 422. Details and the standards each item
meets: docs/SECURITY_UPDATES.md.

## Folder structure

```
backend/
  app/
    main.py            builds the app: middleware, routers, health check
    core/              config, logging, formatting, models (InputModel), security; later
                       ports.py, container.py, db.py (logical DB names only)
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
      quotas/          per-user limits and Groq rate limiting
      voice/           voice questions (English, Hinglish)
      uploads/         founder documents
      consultant/      Personalised Call requests
      privacy/         DPDP deletion job (only hard-delete path)
      pricing/         per-stage plans and prices (on hold until prices are decided)
  migrations/
    alpha/             Alembic for the Alpha DB
    stage/             Alembic for stage1-stage4 (same schema)
  tests/
    core/              security baseline and formatting
    adapters/
    features/<feature>/  mirrors app/features
```

Each feature folder holds `models.py`, `service.py` (the only entry point for other features),
`repository.py`, and `routes.py` / `tasks.py` when needed.

## Built features

### sessions
A session is one chat with the board for one business. Its row is in Alpha (`chats`); its
messages are in the business's stage DB (`messages` in stage1-stage4), fixed when the
session starts, so old sessions stay put after a stage change. All endpoints need sign-in
and consent.
- `POST /api/businesses/{business_id}/sessions` (201): optional `{"title"}` (1-80 characters,
  default "New session"). Over `MAX_SESSIONS_PER_BUSINESS` gives 409 `session_limit`.
- `GET /api/businesses/{business_id}/sessions?limit=50`: most recently active first (1-100).
- `GET /api/sessions/{chat_id}?before_seq=&limit=50`: the session and a page of messages,
  oldest first. For older messages, pass the first message's `seq` as `before_seq`.
- Someone else's (or a deleted) session or business gives 404 `not_found`; the stage DB is
  never touched for it.
- For the boardroom: `service.get_chat()` (ownership and routing) and `service.add_message()`
  (role `founder` up to 2,000 characters, `board` up to 6,000; numbers each message in order
  inside the INSERT; a unique `(chat_id, seq)` constraint stops duplicates).
- No Redis yet: the stage DB is found with one indexed Alpha query. Redis comes with `quotas`.
- Stage-DB migrations live in `migrations/stage/` and need `-x db=stage1` (to `stage4`).

### businesses
A founder's businesses, each with its stage chosen once at creation. All endpoints need
sign-in; all but form-options need consent (`consent.service.require_consent`).
- `GET /api/businesses/form-options`: industries and sizes, with labels (labels in
  `app/features/businesses/config.py`; industry values match the KB's `sector` names).
- `POST /api/businesses` (201): `name` (1-80 characters, trimmed, no control characters),
  `industry`, `size`, `team_size` (1 to 1,000,000, including founders), `stage` (1-4), and
  optional `capital_inr`, `users`, `paying_users`. Returns the business plus stage-fit
  `warnings` (never a refusal). Over `MAX_BUSINESSES_PER_USER` gives 409 `business_limit`.
- `GET /api/businesses`: the founder's businesses, newest first.
- `GET /api/businesses/{business_id}`: one business. Someone else's, a missing one, or a
  deleted one gives 404 `not_found`; a malformed ID gives 422.
- Alpha table `businesses`: owner `user_id`, `stage` and `stage_db` (checked by constraints),
  `deleted_at` for soft delete. Every query filters by `user_id` and skips deleted rows.
- `stages.service.stage_db(stage_id)`: which stage database holds a stage's sessions.
- Not yet: editing, stage changes (with `stage_history`), deleting (the `privacy` feature).

### consent
The first sign-in consent screen. Text and version in `app/features/consent/config.py`
(`draft: true` until Disha approves the wording; change `CONSENT_VERSION` whenever the text
changes, and every founder is asked again).
- `GET /api/consent`: the text and the founder's status (`accepted` for the current version,
  `anonymised_use`, `accepted_at`).
- `POST /api/consent` (201): `{"version", "accept_storage": true, "accept_disclaimer": true,
  "anonymised_use": false}`. The two required items must be a real JSON `true`. An older
  `version` gives 409 `consent_outdated`. Post again to change `anonymised_use` (off by default).
- Alpha table `consent_records`: rows are only added, never changed (the record of what was
  agreed and when). The latest row per founder is their current choice.
- `service.require_consent`: dependency for later features. Signed in but no current consent
  gives 403 with `"code": "consent_required"`.

Expected refusals (403, 409, ...) are raised as `ApiError(status, code, detail)` from
`app/core/security.py`; the body is `{"detail", "code", "request_id"}`.

### users
Sign-in with Clerk, and the founder's own row in Alpha.
- `service.current_user`: FastAPI dependency that checks the `Authorization: Bearer <token>`
  Clerk session token (RS256 signature with `CLERK_JWT_KEY`, `exp`, `nbf`, `iss`, `azp`, user
  ID format). No call to Clerk. `app/main.py` puts it on every router except `/api/health`.
  A missing or bad token gives 401 "Sign-in required." with `WWW-Authenticate: Bearer`; the
  log records the reason code, never the token.
- `GET /api/users/me`: the founder's `user_id` (the Clerk user ID) and `created_at`. The row is
  created on the first call. The user ID comes only from the token.
- Alpha table `users` (migration `2026_12_01_41ec97a589bb_create_users.py`): `user_id`,
  `created_at`, `deleted_at`. No name, email or phone: Clerk holds those.
- Other features take the founder with
  `user: Annotated[CurrentUser, Depends(users.service.current_user)]`.

To try it in Swagger: sign in on a frontend page that uses this Clerk app, run
`await window.Clerk.session.getToken()` in the browser console, and paste the token into the
Authorize button on `/docs`. That page's origin must be in `CLERK_AUTHORIZED_PARTIES`.
Tokens last about a minute, so get a fresh one before each try.

### DB foundation (`app/core/` and `app/adapters/`, not a feature folder)
How every feature reaches Oracle. No endpoints.
- `core/ports.py`: the `Database` interface: `fetch_one`, `fetch_all` (needs
  `FETCH FIRST :limit ROWS ONLY`, max 1,000 rows), `execute`, `execute_many`. SQL with `:name`
  placeholders; values passed separately. Rows come back as dicts, NUMBER as `Decimal`.
- `core/db.py`: logical names (`alpha`, `stage1`-`stage4`, `maint`) to settings; `Databases`
  registry; `get_databases` dependency; SQL rules checked before every statement (reads are
  SELECT/WITH; writes are INSERT/UPDATE/DELETE/MERGE; UPDATE and DELETE need WHERE; no DDL).
- `adapters/oracle/database.py`: python-oracledb thin mode, one pool per database (min 1,
  max 4), timeouts on connect, pool wait and each query.
- `adapters/fake/database.py`: `FakeDatabase` for feature tests (queue answers, read calls).
- `core/container.py`: opens the pools at startup, checks each database, logs the result.
- A database that is not set up or is down gives 503 "Service temporarily unavailable." with
  the request ID. The log gets the logical name and an error code, never the host.
- Alembic for Alpha (`alembic.ini`, `migrations/alpha/`). No tables yet. Downgrades raise an
  error; a test fails if a migration removes or renames anything.

Usage in a feature (repository code):
```python
row = await databases.get("alpha").fetch_one(
    "SELECT name FROM users WHERE user_id = :user_id", {"user_id": user_id}
)
```

### stages
The stage -> agents table from docs/BOARD.md, in `app/features/stages/config.py` (the only copy).
- `GET /api/stages`, `GET /api/stages/{id}`: stage ranges, allowed agents, max agents, debate, and `deep`
  (Deep mode settings, or null when the stage has none; only Scaling has them).
- `POST /api/stages/{id}/fit-check`: soft warning when New Business numbers don't fit the stage. Saves nothing.
- `service.check_plan(stage_id, executives, deep)`: the boardroom calls this before running agents (rule 18).

### calculators
All money maths (rule 19). Agents call `service.py` and quote the result; the model never calculates.
Rules are in docs/DECISIONS.md, "Calculator rules".
- `POST /api/calculators/<name>` for: `gross-margin`, `contribution-per-unit`, `burn-rate`, `runway`,
  `break-even-units`, `break-even-revenue`, `cac`, `ltv`, `ltv-to-cac`, `cac-payback`. Saves nothing.
- Every result has the same shape: `name`, `status` (`ok` or `cannot_compute`), `value` (a string such
  as `"2.35"`, or null), `unit`, `formula`, `inputs`, `reason`, `message`.
- "Can't be calculated" is a normal 200 answer with a `reason`. Bad input (negative money, more than 13
  whole digits or 2 decimals, a percentage above 100, an unknown or missing field) is a 422 error.
