# Security updates

What has been done for security, in which file, and why. Newest first. Add to this file in the same change
as any security work (CLAUDE.md rules 21-33). File paths are relative to `backend/app/` unless shown in full.

## Request tracing across the boardroom and knowledge base

The backend generates each request ID and uses it as a trace ID in model, retrieval and
boardroom outcome logs. The KB keeps its own request ID for each call and adds the shared
trace ID only after its existing signature and replay checks pass. The trace header is
optional, checked for format and used only for logging. Retries reuse the trace ID and
keep their existing signing and nonce behavior.

To investigate a session, search both services' logs for the value from the backend's
`X-Request-ID` response header, using the `trace_id` field. Model and retrieval logs
include timings and outcomes. The new log entries omit prompts, answers, documents,
credentials and provider error payloads. The boardroom tests also check that numbers
found only in ordinary retrieved or uploaded text cannot bypass verdict validation.

## 2026-12-31 — Evaluation access and metrics

Only the protected admin app exposes GET /api/admin/evaluations. The configured summary
is size-limited and validated, with no request-controlled paths or raw responses. Daily
Redis keys expire after seven days and contain no founder IDs, prompts, documents, notes
or replies. The workflow uses read-only checkout with no persisted credentials and
uploads only the summary. Reports and synthetic saved answers stay ignored by Git.

## Standards we follow

| Standard | What it covers for us |
|---|---|
| OWASP ASVS 5.0, **Level 2** | Requirements for the application code. Chapters are cited as V1 to V17 (for example V2 Validation and Business Logic, V16 Security Logging and Error Handling). |
| OWASP API Security Top 10 (2023) | The most common API attacks, cited as API1 to API10. |
| OWASP Top 10 for LLM Applications (2025) | Model risks such as prompt injection (LLM01) and improper output handling (LLM05). |
| NIST SSDF (SP 800-218) | How we build software: practices PO, PS, PW and RV. |
| NIST CSF 2.0 | How we run and respond: Govern, Identify, Protect, Detect, Respond, Recover. |
| CISA Secure by Design | Secure defaults, removing whole classes of bugs, being open about security. |
| CIS Benchmarks | Hardening for servers, Docker, Oracle DB and the OCI accounts, once infra is built. |

## Status at a glance (2026-12-01)

| Area | Status |
|---|---|
| SQL injection | The only way to run SQL is the `Database` port: bind variables, fixed SQL text (`LiteralString`), statement checks before each run, ruff S608. No tables or queries exist yet. |
| Database safety | Done for the foundation: no DDL at runtime, no UPDATE/DELETE without WHERE, row limits, downgrades off, tests can't reach a real database. |
| Input validation | Done for every current endpoint: unknown fields rejected, limits on every number. |
| Sign-in and access control | Done: Clerk tokens checked on every endpoint except `/api/health` and the signed payment webhook (deny by default). Ownership checks by `business_id` come with `businesses`. |
| Security headers, body limits, error handling, request log | Done. |
| Secrets | Database passwords are `SecretStr` settings from env vars; never in code, URLs or logs. `.env.example` still to do. |
| Rate limiting | Not yet (Cloudflare rules and the `quotas` feature). |
| Dependency vulnerability scanning | Not yet (a new tool needs the user's OK). |
| Infra hardening (CIS) | Not yet (no infra built). |

## 2026-12-28: One action hook in the frontend (double-click guard)

No new packages, no backend change. The 14 copies of "busy, try, catch, show the error" in 12
components became one hook, `frontend/src/shared/lib/useAction.ts`.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Double-click guard | A second click that arrives before React turns the button off is ignored, so a quick double click can't create two payment links, two call requests or two delete requests. The backend checks stay as they are (open payment links are reused, quotas are atomic). | `frontend/src/shared/lib/useAction.ts`, used by billing, boardroom, businesses, consent, consultant, memory, privacy, sessions and uploads | V2 business logic; API6 |
| Errors shown the same way | Every action shows the backend's message through the one `errorText()`, which shows only the message the backend chose. | same | rule 24 |
| Privacy screens | `DeleteAccount.tsx` and `DeleteBusiness.tsx` use the hook. What they send and when is unchanged (the typed confirmation is still required); flagged for both developers' review under Rule 0. | `frontend/src/features/privacy/components/` | Rule 0 |

## 2026-12-28: Board sessions when the founder leaves (dropped connection)

No new packages, no new endpoints, no change to what an endpoint accepts. Found by testing: when a
founder closed the tab mid-session, Starlette (ASGI 2.3, which uvicorn reports) cancels the
stream, and the cleanup in `finally` was cancelled at its first database call. The session's
model cost was never saved, so the daily spend limit could not see it.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Cleanup always finishes | The end-of-session bookkeeping (quota and model cost) runs as its own task and the stream waits for it with `asyncio.shield`, so a cancelled stream can't stop it. A database or Redis problem in it is logged, not raised. | `features/boardroom/service.py` (`_settle`, `_SETTLING`) | rule 20; V2 business logic; API6 |
| No free sessions by leaving | The board session goes back only when our side fails before the answer is saved. A founder who leaves after the first model call has started keeps it used (fair-use count too). Leaving before any model call gives it back, since nothing was spent. | `features/boardroom/service.py` (`_End`) | V2; API6 (unrestricted access to business flows) |
| Answer saved means used | The session counts as used as soon as the answer message is saved, even if saving the verdict details then fails, because the founder sees the answer on reload. | `features/boardroom/service.py` | V2 |
| Clarifying questions count for fair use | A clarifying question still gives the board session back, but today's fair-use count stays, so vague questions can't be used for unlimited free Strategist calls. | `features/quotas/service.py` (`refund(fair_use_too=False)`), `features/boardroom/service.py` | rule 20; API4 |
| Logs | `board session dropped` (warning, with the step only) and `board session not given back` (error, with the error type only). No question text or IDs. | `features/boardroom/service.py` | rule 26; V16 |
| Tests | `tests/features/boardroom/test_service.py`: leaving while an agent works (cancelled exactly as Starlette does, with a database fake that waits like a real one), leaving during the first model call, leaving before any call, the stream closed at an event (ASGI 2.4), an answer saved before a database error, a bug on our side, a failed give-back, the clarifying question. `tests/features/quotas/test_service.py`: refund keeping the fair-use count. The leaving test fails on the old code (cost not saved). | | rule 32 |

## 2026-12-27: Code cleanup (duplicates and dead code)

No new packages, no new endpoints, no change to what any endpoint accepts or returns. Duplicate
helpers moved to one place each, so a fix is made once. `privacy/` was not touched (Rule 0).

| Control | What it does | Files | Standards |
|---|---|---|---|
| One retry wait, NaN refused | Groq and Bedrock share `retry_wait_s`; a `retry-after: nan` header used to give a NaN sleep, now it falls back to backoff. Still 0 to 30 s. | `core/retry.py`, `adapters/groq/llm.py`, `adapters/bedrock/llm.py` | rule 29 |
| One reply check for the KB | Every KB reply goes through one `_parse()` (strict shape, else "unreadable reply"), so no call can skip it. | `adapters/kb_client/client.py` | rule 29; API10 |
| Bind variables kept | The quotas read uses one `:period_start` bind instead of three; still fixed SQL, filtered by `user_id`, with a row limit. | `features/quotas/repository.py` | rule 9, rule 21 |
| Tests | `tests/core/test_retry.py` (bad and large headers stay in range, NaN), `tests/core/test_dates.py`; all earlier tests unchanged except the quotas read's bind names. | | rule 32 |

## 2026-12-27: Busy message after a Groq daily limit

No new packages, no new endpoints. Groq's `retry-after` on a 429 is now read, only to pick the
founder's message.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Untrusted header checked | `retry-after` is used only when it is a number from 0 to 86,400 seconds; missing, text, negative, `nan`, `inf` or longer than a day gives None (the plain "a minute" message). | `adapters/groq/llm.py` | rule 29; API10 |
| Still fail fast | A 429 is still never retried or slept on, whatever the header says, so a bad header can't hold a request open. | `adapters/groq/llm.py` | rule 20; API4 |
| Fixed messages | The founder's text is built from fixed words and a whole number of minutes or hours; nothing from Groq's reply is shown. The quota is given back as before. | `features/boardroom/service.py` | rule 24; V16 |
| Logs | The busy log line adds only `retry_after_s` (a number). | `adapters/groq/llm.py` | rule 26 |
| Tests | `tests/adapters/test_groq.py` (wait passed on and never slept on; 7 bad or missing headers give None), `tests/features/boardroom/test_service.py` (7 waits and their messages, quota given back). | | rule 32 |

## 2026-12-26: KB attack tests, and the weaknesses they found

No new packages. File paths are relative to `kb/`.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Attack list and live test | Ten attacks on the answer model (direct, Hinglish, and hidden in a page) run against the real model; one that works fails the gate. New tricks are added here first. | `eval/attacks.toml`, `scripts/eval_ask.py` | LLM01; NIST SSDF PW.8 |
| Questions that instruct the AI | Refused before any search or model call; the founder gets the fixed reply. A narrower list than for files, so ordinary questions about rules or instructions still work. | `app/features/ask/service.py`, `app/core/injection.py` | LLM01 |
| Web pages that instruct or speak to an AI | The whole page is dropped before ranking (stricter scan than for uploads); only the site's name is logged. | `app/features/websearch/service.py` | LLM01 |
| Stronger scan (uploads too) | Also catches invisible characters, look-alike letters, phrases split over two lines, and Hinglish. | `app/core/injection.py` | LLM01 |
| Web and email addresses in answers | Any ending counts, look-alike characters included; checked in linear time, so no text can hold up the service. An address must be in the source the sentence cites; from a web page, and in general guidance, only government sites. | `app/features/ask/check.py` | LLM05 |
| The prompt stays inside | An answer that repeats six words in a row of the prompt's rules is refused. | `app/features/ask/service.py` | LLM07 |
| `GET /ready` | Signed like every other route; says only ok or 503. The watcher's emails hold no address, key or data. | `app/main.py`, `scripts/kb_watch.py` | ASVS V16; NIST CSF DE |

## 2026-12-25: Pro carry-over and standard models; quick questions removed

No new packages. One additive migration (`2c9f4a7e1b63`: `allowance_usage.carried_in`, NOT NULL
DEFAULT 0, check 0-100). Removing `features/quick_questions/` also removes its endpoint, so there is
less attack surface.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Server decides, never the browser | Whether a session is standard, and how many sessions carry over, come only from the plan config and the founder's own rows; no request field can ask for either (the ask body still rejects unknown fields). Tokens are never standard. | `features/quotas/service.py`, `features/boardroom/routes.py` | API3, API6; V2 |
| Race-safe limit | The limit stays one MERGE: `used < :limit + carried_in`; the carried number is written only when the row is created, so two requests at once can't both take the last session or carry over twice. A check constraint keeps `carried_in` between 0 and 100. | `features/quotas/repository.py`, migration `2c9f4a7e1b63` | API4; V2 |
| Ownership in every query | The carry-over reads filter by `user_id` (and plan, paid status and dates for Pro monthly); fixed SQL with bind variables, `FETCH FIRST :limit ROWS ONLY`. | `features/quotas/repository.py`, `features/billing/repository.py` | rule 9, rule 21; API1 |
| Cost limits | Standard sessions still count toward fair use (10 a day). The daily spending limit is checked again for the standard models; over it, 503 and the fair-use unit is given back. Any other error there also gives it back. | `features/boardroom/routes.py` | rule 20; API4 |
| Model allow-list | Standard models come from a fixed map (`ModelTier.STANDARD`); `on_standard_models` refuses any plan that does not go on with standard models. | `features/plans/service.py`, `features/agents/config.py`, `features/boardroom/config.py` | rule 30; LLM06 |
| Logs | No new log lines with personal data; the status event carries only `"models": "standard"`. | `features/boardroom/service.py` | rule 26 |
| Tests | `tests/features/quotas/test_service.py` (carry-over sums, caps, no stacking, the gap rule, standard reservations, tokens never standard, no extra reads), `tests/features/billing/test_service.py` (month-before query filters, plans without autopay never query), `tests/features/boardroom/test_routes.py` (standard run on Haiku, spending limit 503 gives fair use back, premium while sessions are left), `tests/features/plans/test_service.py`. | | rule 32 |

## 2026-12-25: A session's earlier answers in full

No new packages. No migration (uses the existing indexes `ix_verdicts_chat` and
`ix_agent_outputs_verdict`).

| Control | What it does | Files | Standards |
|---|---|---|---|
| Access | Sign-in and consent; the session must be the founder's own (`sessions.get_chat`), else 404 before the sessions DB is read. Both queries filter by `business_id` (the join filters both tables) and `chat_id`. | `features/verdicts/routes.py`, `features/verdicts/repository.py` | rule 9, 23; API1 |
| SQL | Fixed text with bind variables only (`:chat_id`, `:business_id`, `:since`, `:limit`); every list ends with `FETCH FIRST :limit ROWS ONLY`; `limit` is 1-100 (422 otherwise), the agent query at most 6 rows per answer. | `features/verdicts/repository.py`, `features/verdicts/service.py` | rule 21, 36 |
| Responses leak nothing extra | Pydantic models list exactly what is sent: no memory summary or new facts, no founder inputs to calculators, no model names or token counts. Money and numbers stay `Decimal`, sent as text. | `features/verdicts/models.py` | rule 24, 25 |
| Stored model output is untrusted | Stored verdicts and calculator results are parsed again with strict models; anything that no longer reads is dropped (verdict null, calculation left out), never an error page. Logs only the verdict ID. | `features/verdicts/service.py` | rule 26, 30; LLM05 |
| Tests | `tests/features/verdicts/test_answers.py`: two queries with the right filters, memory fields and inputs not sent, unreadable data dropped, 404 for someone else's session with nothing read, limit 0/101/abc is 422, bad ID 422, 401 without sign-in, 403 without consent. | `tests/features/verdicts/test_answers.py` | rule 32 |

## 2026-12-25: Founder website, final design (frontend)

No new packages. No backend change.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Sign-in pages | Our own public `/sign-in` and `/sign-up` pages hold Clerk's form (Clerk handles passwords; we never see them). The route guard is unchanged: founder-only pages still call `auth.protect()`, which now sends signed-out visitors to `/sign-in`. `/sessions` (All sessions) is covered by the existing `/sessions(.*)` rule. | `frontend/src/proxy.ts`, `frontend/src/features/auth/components/AuthProvider.tsx`, `frontend/src/features/auth/components/SignInPanel.tsx`, `frontend/src/app/sign-in/`, `frontend/src/app/sign-up/` | V6 Authentication; rule 23 |
| What is shown is not access | `SignedInOnly` and the sidebar's "current business" only change what the page shows. The business ID comes from data the page already loaded from the backend, never from the URL alone; every API call is still checked by the backend (Clerk token, ownership by `business_id`). | `frontend/src/features/auth/components/SignedInOnly.tsx`, `frontend/src/shared/lib/currentBusiness.tsx` | rule 23; API1 |
| Model output stays text | The new verdict, numbers and session views render model and backend text through React only (escaped), never as HTML; calculator values are reformatted as text, never parsed into JavaScript numbers. | `frontend/src/features/boardroom/components/VerdictView.tsx`, `frontend/src/features/boardroom/numbers.ts` | rule 25, 30; LLM05 |

## 2026-12-25: Paid models on Amazon Bedrock (India-only routing)

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Data stays in India | The Bedrock adapter only calls `ap-south-1` or `ap-south-2` (settings allow only these) and refuses any model ID that is not an India geographic inference profile (`in.`), before any network call. | `adapters/bedrock/llm.py`, `core/config.py` | rule 10; DPDP Act |
| Outbound calls | HTTPS only, timeout on every call, capped retries on 5xx and network errors, no retry on 429, reply treated as untrusted and parsed strictly; the model ID is URL-quoted into one path segment. | `adapters/bedrock/llm.py` | rule 29, 30; API10; LLM05 |
| Logs | Only status, model and AWS's error type (cleaned to letters); never the prompt, the reply or AWS's error message, which may quote the prompt. | `adapters/bedrock/llm.py`, `adapters/router/llm.py` | rule 26 |
| Secrets | `BEDROCK_API_KEY` is a `SecretStr` from env only; tests use a made-up value so a real key in a shell never reaches them. Outside code: limit the key's IAM user to `bedrock:InvokeModel` on the India profiles, set an expiry date, renew it. | `core/config.py`, `tests/conftest.py` | rule 27; CIS AWS |
| Fail closed | Production refuses to start with paid models on (`DAILY_SPEND_LIMIT_USD` above 0) and no Bedrock key; billing refuses to sell a paid plan without it; a provider without a key answers 503, never falls back to another provider. | `core/config.py`, `features/billing/service.py`, `adapters/router/llm.py` | rule 28; CISA Secure by Design |
| Spending | Every model has a price (unknown models are refused); prices err high (list plus 10%); daily spend limit; AWS budget action blocks Bedrock at the monthly budget (account setup). | `features/usage/config.py` | rule 20; LLM10 |

## 2026-12-25: Admin dashboard, slice 4 (Deletions page with Restore)

No new packages. No migration (the `deleted_at` indexes already exist).

| Control | What it does | Files | Standards |
|---|---|---|---|
| Rule 9 exception, contained | The waiting lists read `users` and `businesses` across founders only in the admin API, behind `require_admin`, 20 rows a page (`FETCH FIRST :limit`), offset at most 10,000. Read only. Approved by the user (ANSWERS 131). The founders' API has no such query or route. | `features/privacy/repository.py`, `features/admin/routes.py` | rule 9, 23, 36; API1, API4 |
| One restore path | Restore calls privacy's `restore_business` / `restore_account` (also used by `purge.py`): KB first, then Alpha, each `UPDATE` by one ID and only inside the 30 days (`deleted_at >= :cutoff`). In production it refuses without the KB, so files and rows can't come back out of step. Nothing in this slice can remove data. | `features/privacy/service.py`, `features/admin/service.py` | rule 0, 9; API6 |
| Input limits | `kind`: only `accounts` or `businesses`; `offset` 0 to 10,000; business ID 32 lower-case hex characters; user ID `user_` plus letters or digits; 422 otherwise, before any query or KB call. | `features/admin/routes.py` | rule 21, 22 |
| Who may call | Admins only (404 for others, 401 signed out). | `features/admin/routes.py` | rule 23 |
| Responses | `DeletionRow` and `RestoreOut` list exactly the fields shown. The reason a restore was refused is one of fixed texts; KB errors never reach the answer. Clerk failure gives the page without names. | `features/admin/models.py`, `features/admin/service.py` | rule 24 |
| Audit, logs | A restore that worked is stored in `admin_activity` (`restored_business`, `restored_account`, with the founder's ID) and logged; a refused one is logged as "admin restore refused" (no IDs or text). | `features/admin/service.py` | rule 26; CSF DE.CM |
| Admin site | Restore asks once more (`window.confirm`, "Only do this if the founder asked"), names the business or the number of businesses that come back, and says autopay stays off. | `admin/src/features/deletions/components/DeletionsList.tsx` | CISA Secure by Design |
| Review | The privacy restore return type and the account-restore race fix touch the delete paths' code: both developers review before merge (CLAUDE.md Rule 0). | `features/privacy/` | rule 0; SSDF PW.7 |

## 2026-12-24: Admin dashboard, slice 3 (Calls queue)

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Rule 9 exception, contained | The queue reads `call_requests` across businesses only in the admin API, behind `require_admin`, 20 rows a page (`FETCH FIRST :limit`), offset at most 10,000. Approved by the user (ANSWERS 130). The founders' API has no such query or route. | `features/consultant/repository.py`, `features/admin/routes.py` | rule 9, 23, 36; API1, API4 |
| Narrow writes | Mark done and cancel change one row: `WHERE request_id = :request_id AND business_id = :business_id AND status = 'requested'`; a second close is 409, so a call is given back at most once, and only to the period it came from. | `features/consultant/repository.py`, `features/consultant/service.py`, `features/quotas/service.py` | rule 0, 9; API6 |
| Input limits | `status`: only `open` or `closed`; `offset` 0 to 10,000; `request_id` 32 lower-case hex characters; 422 otherwise, before any query. Business names are read with 20 bound IDs, never joined into SQL. | `features/admin/routes.py`, `features/businesses/repository.py` | rule 21, 22 |
| Who may call | Admins only (404 for others, 401 signed out), as in slices 1 and 2. | `features/admin/routes.py` | rule 23 |
| Responses | `CallRow` lists exactly the fields shown; no `period_start`. Clerk failure gives the page without names, not an error with details. | `features/admin/models.py`, `features/admin/service.py` | rule 24 |
| Audit, logs | Mark done and cancel are stored in `admin_activity` (`marked_call_done`, `cancelled_call`, with the founder's ID) and logged as "admin action" and "call request done" / "call request cancelled by Disha". The founder's note is never logged. | `features/admin/service.py`, `features/consultant/service.py` | rule 26; CSF DE.CM |
| Admin site | Mark done and Cancel ask once more (`window.confirm`) before acting; the note is shown as text (React escapes it), never as HTML. | `admin/src/features/calls/components/CallsQueue.tsx` | ASVS V5 (output encoding) |
| Migration | `8d3a6c1e4f52` adds one index only. Applied only to DISHA_TEST. | `migrations/alpha/versions/2026_12_24_8d3a6c1e4f52_call_requests_status_index.py` | rule 0, 36 |

## 2026-12-24: Admin dashboard, slice 2 (Check with Razorpay)

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| One confirmation path | The admin check only asks Razorpay and passes its answer to the same `_confirm` / `_confirm_month` as the signed webhook, which check amount, INR and payment page (or subscription) against our record, refuse a payment already used for another order, and are idempotent. There is no way to mark an order paid by hand. | `features/billing/service.py` (`admin_check_payment`) | rule 25; API6 |
| Ownership | The order is read with `user_id = :user_id` (the founder in the path); another founder's order or autopay setup is 404 and Razorpay is not asked. | `features/billing/service.py`, `features/billing/repository.py` | rule 9, 23; API1 |
| Input limits | `order_id`: 32 lower-case hex characters; `user_id`: the slice 1 pattern; 422 otherwise, before any query. POST only. | `features/admin/routes.py` | rule 22 |
| Who may call | Admins on `ADMIN_USER_IDS` only (404 for others, 401 without sign-in), as in slice 1. The founders' API has no such route. | `features/admin/routes.py`, `app/admin_main.py` | rule 23 |
| Outbound | Razorpay through the existing adapter (HTTPS, timeout, capped retries). Down or no keys gives 503 `payments_unavailable` with no detail. | `app/admin_main.py`, `adapters/razorpay/` | rule 29 |
| Responses | `PaymentCheck` lists exactly order ID, autopay, outcome and plan end; no payment link. Autopay setups on the founder page carry no link or Razorpay ID. | `features/billing/models.py` | rule 24 |
| Audit | Each check that reached Razorpay is stored in `admin_activity` (`checked_payment`, admin, founder) and logged as "admin payment check" with the order ID and outcome; a mismatch is also logged as an error by `_confirm`. No personal data in the log. | `features/admin/service.py` | rule 25, 26; CSF DE.CM |
| Migration (Rule 0) | `5b9e1f3c7d20` drops and re-adds `ck_admin_activity_action` with more allowed actions; no row changes. Approved by the user (ANSWERS 128), SQL printed first, applied only to DISHA_TEST (6 rows before and after). | `migrations/alpha/versions/2026_12_24_5b9e1f3c7d20_admin_activity_more_actions.py` | rule 0 |

## 2026-12-24: Admin dashboard, slice 1 (read only)

New packages only in the new `admin/` site, at the same versions as `frontend/` (approved, ANSWERS 122).
No new backend packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Separate app | The admin routes exist only in `app/admin_main.py`; the founders' API (`app/main.py`) never mounts them. Both apps share one `install()` for security headers, body limits, request IDs, CORS and error answers, so nothing is duplicated or skipped. | `app/admin_main.py`, `core/security.py`, `app/main.py` | rule 23, 28; ASVS V4 |
| Admin list, deny by default | Every admin route depends on `require_admin`: a valid Clerk token whose user ID is in `ADMIN_USER_IDS` (at most 20, each `user_...`, checked at startup). Anyone else gets 404 "Not found.", the same as a missing page, so the admin API can't be found by probing. An empty list lets nobody in and is logged at startup. | `features/admin/service.py`, `features/admin/routes.py`, `core/config.py` | rule 23; API1, API5 |
| Input limits | `q`: 1 to 100 characters, letters, digits, spaces and `@ . + ' - _` only (422 otherwise). `offset`: 0 to 10,000. `user_id` in the path: `user_` and 1 to 59 letters or digits. Clerk lookups by ID re-check each ID and send at most 100. | `features/admin/config.py`, `features/admin/routes.py`, `adapters/clerk/accounts.py` | rule 22; API4 |
| SQL | The founders' IDs from Clerk are bound one per variable (`:u0` to `:u19`, unused ones NULL), never joined into SQL text; every list query ends with `FETCH FIRST :limit ROWS ONLY`. | `features/users/repository.py`, `features/billing/repository.py` | rule 21, 36 |
| Clerk calls | HTTPS only, the shared timeout, capped retries on 429, 5xx and network errors. A reply that is not a JSON list is an error (503 to the admin). Names and emails are kept to printable characters and cut to a fixed length before use (untrusted input). | `adapters/clerk/accounts.py` | rule 29; ASVS V12 |
| Responses | Exact Pydantic models; amounts are `Decimal`; Razorpay payment links are never sent to the admin site. | `features/admin/models.py`, `features/billing/models.py` | rule 24, 25 |
| Activity log, logs | Each list, search and founder view is stored in `admin_activity` (admin ID, action, founder ID if one was viewed) and logged as "admin action" with the action only. The search text is never stored or logged. Denied calls are logged as "admin access denied". | `features/admin/service.py`, `features/admin/repository.py` | rule 26; CSF DE.CM |
| Personal data | Names and emails stay in Clerk and are read on each request, not copied. When a founder's account is purged, the DPDP job sets `subject_user_id` to NULL in `admin_activity` before the user row goes (delete path: both developers review before merge to main). | `features/privacy/repository.py`, `features/privacy/service.py` | rule 0, 10; DPDP |
| Last seen | Written once a day at most, gated by a Redis key that includes the user ID and the India date; the UPDATE has `WHERE user_id = :user_id` and only moves the date forward. | `features/users/service.py`, `features/users/repository.py`, `features/consent/routes.py` | rule 9, 35 |
| Admin site | Every page needs Clerk sign-in (`proxy.ts`); the backend checks the admin list on every call anyway. Pages carry `noindex, nofollow`; no `X-Powered-By`. | `admin/src/proxy.ts`, `admin/src/app/layout.tsx`, `admin/next.config.ts` | ASVS V14 |
| Frontend fix | `/call` (Personalised Call) now needs sign-in in the founders' `proxy.ts`, like the other founder pages. The backend already refused its API calls without a token. | `frontend/src/proxy.ts` | rule 23 |
| Migration | `7e2b5d8c3a41` is additive only (one column, one table, indexes). Applied only to the local test schema. | `migrations/alpha/versions/2026_12_24_7e2b5d8c3a41_admin_last_seen_and_activity.py` | rule 0 |

## 2026-12-24: Consultant calls

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Input limits | Body `CallRequestInput` (extends `InputModel`, unknown fields 422): `note` optional, trimmed, at most 500 characters. Business and request IDs are 32 lower-case hex characters (422 otherwise). Request IDs are made by the server (`uuid4`). | `features/consultant/models.py`, `features/consultant/routes.py` | rule 22, 27; API3 |
| Ownership | Sign-in and consent required. The business is read with its owner (another founder's gives 404). Every `call_requests` query has `business_id = :business_id`; a request of another business gives 404. | `features/consultant/service.py`, `features/consultant/repository.py` | rule 9, 23; API1 |
| Plan limit | Free 403 before any query; the call is taken atomically from `allowance_usage` (the same MERGE as sessions); used up gives 403 (one-time plans) or 429 with Retry-After (Pro). A failed save gives the call back. A cancel changes the status only from `requested`, then gives the call back, so it is given back once. | `features/consultant/service.py`, `features/quotas/service.py`, `features/quotas/repository.py` | rule 18; API4, API6 |
| Contact settings | Phone (+91 mobile), email and Topmate link have strict shapes checked at startup; the link must be `https://topmate.io/...` with no query string, so no other site or `javascript:` link can reach the page. Shown as links with `rel="noopener noreferrer"`. | `core/config.py`, `frontend/src/features/consultant/components/CallPage.tsx` | rule 28, 29, 30 |
| Personal data | No phone or email is stored with a request (ANSWERS 115); the note stays in Alpha (India) and is never sent to a model. The DPDP job deletes a deleted business's `call_requests` before the business row (delete path: both developers review before merge to main). | `features/consultant/`, `features/privacy/repository.py` | rule 0, 10; DPDP |
| Migration (Rule 0) | `4c7d2e9a1b36` drops and re-adds the check constraint `ck_allowance_usage_kind` to allow `call`; no row changes. Approved by the user (ANSWERS 116) and applied only to the local test schema. | `migrations/alpha/versions/2026_12_24_4c7d2e9a1b36_create_call_requests.py` | rule 0 |
| Logs | "call requested" with the plan and whether a note was given; "call request cancelled". Never the note. | `features/consultant/service.py` | rule 26 |

## 2026-12-24: Chat language rule, Copy and Make a branch

No new packages (spaCy is already used by Presidio).

| Control | What it does | Files | Standards |
|---|---|---|---|
| Language rule | A board question or quick question in a language other than English or Hinglish gets 422 `other_language` before quotas, redaction or any model call. The check works paragraph by paragraph, so a foreign paragraph hidden in an English question is caught. Reached through the `Redactor` port; the fake marks foreign text by test markers. | `adapters/presidio/language.py`, `adapters/presidio/redactor.py`, `core/ports.py`, `features/agents/service.py`, `features/boardroom/routes.py`, `features/quick_questions/service.py` | rule 11, 20, 30; LLM01, LLM10 |
| Branch ownership | Sign-in and consent required. The session is read with its owner (another founder's gives 404). The answer is read by `verdict_id`, `chat_id` and `business_id`; one from another session gives 404 "Answer not found." IDs are 32 hex characters (422 otherwise). | `features/verdicts/routes.py`, `features/verdicts/service.py`, `features/verdicts/repository.py` | rule 9, 23; API1 |
| Branch input | The endpoint takes no body; any body is ignored. All new IDs come from the server (`uuid4`). The title is built by the server and cut to 80 characters. At most 100 messages are copied. | `features/verdicts/service.py`, `features/sessions/service.py` | rule 22, 27; API3, API4 |
| Branch writes | Every insert carries `business_id`; reads filter by it. The session limit (409) is checked before anything is copied. Messages and answers are bulk inserts; the Alpha chat row is written last, so a failed copy leaves no session the founder can open. Feedback is never copied. Nothing is deleted or changed in the original session. | `features/sessions/repository.py`, `features/sessions/service.py`, `features/verdicts/repository.py` | rule 0, 9, 36; API4 |
| Logs | Language refusal: one line, never the text. Branch: the counts of copied messages and answers only. | `features/agents/service.py`, `features/verdicts/service.py` | rule 26 |

## 2026-12-23: Uploads (KB /documents)

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Input limits | Body is `UploadInput` (extends `InputModel`, unknown fields refused): `file_name` 1-200 characters with no `/`, `\` or control characters, ending that fits `kind`; `kind` one of six; `content` strict base64 (no spaces or newlines), not empty, at most 10 MB decoded. The content must start like its kind (PDF, ZIP/DOCX, JPEG, PNG signatures); TXT and CSV must be UTF-8 without NUL. Path IDs: business 32 hex, document a lower-case UUID4. Bad input gets a 422 and is not echoed. | `features/uploads/models.py`, `features/uploads/routes.py` | rule 22; ASVS V2, V5 |
| Body size | Only `POST /api/businesses/{32 hex}/documents` may send up to 14.2 MB (a 10 MB file in base64 plus JSON); every other path and method keeps the normal limit, checked from Content-Length before the body is read. | `core/security.py` | rule 28; API4 |
| Ownership | Sign-in and consent required; the business is read with its owner, so another founder's business gives 404. Every documents query has `business_id = :business_id`; a file of another business gives 404. The document ID is made by the server (`uuid4`), never by the browser. | `features/uploads/service.py`, `features/uploads/repository.py` | rule 9, 13, 23; API1 |
| Plan and limits | Free plan 403; 20 files per business; 10 uploads a day per founder (Redis counter, India date, given back if the reading fails); at most 2 files read by the KB at once. | `features/uploads/service.py`, `features/plans/config.py` | rule 18, 20; API4 |
| Delete path (Rule 0) | Removing deletes one file: the KB first (it needs "delete permanently"), then one row by `document_id` and `business_id`. If the KB fails, nothing is removed. A file still being read can't be removed. The DPDP job also deletes a deleted business's `documents` rows, before the business row. Both need review by both developers before merge to main. | `features/uploads/service.py`, `features/uploads/repository.py`, `features/privacy/repository.py` | Rule 0; DPDP |
| Personal details | The file is not kept here. The KB removes personal details before storing passages; the business name is sent as a name to keep. | `features/uploads/service.py` | rule 10, 11; DPDP |
| Prompt injection | The KB refuses a file whose lines look like instructions to the AI (`needs_changes`, nothing stored). The flagged lines are stored as ASCII-only JSON (at most 10 lines of 300 characters, under 4,000 bytes) and shown as escaped text. | `features/uploads/service.py`, `frontend/src/features/uploads/components/DocumentList.tsx` | rule 30; LLM01 |
| KB reply untrusted | Strict shape (status one of two, passage counts in range, at most 50 flagged lines of 1,000 characters); the reply must name the same document, or it counts as a failure. The one KB text passed on is its 422 sentence on `/documents` saying why a file could not be read (written for the founder, never file contents, kb/CLAUDE.md): used only when `detail` is a single string, characters that don't print dropped, cut to 300 characters, stored in `documents.message`, never logged, shown as escaped text. Any other KB error gets our own message. | `adapters/kb_client/client.py`, `features/uploads/service.py`, `frontend/src/features/uploads/components/DocumentList.tsx` | rule 24, 26, 29, 30 |
| Outbound call | Signed like `/retrieve`, HTTPS in production, 180 s for `/documents` and no retry (a retry would read the file again); `/documents/delete` 8 s with one retry (safe to repeat). | `adapters/kb_client/client.py` | rule 29 |
| Logs | Kind, size, status, passage count and time. Never the file name, its content or the flagged lines. | `features/uploads/service.py` | rule 26 |

## 2026-12-23: Quick questions (KB /ask)

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Input limits | Body is `QuickQuestionInput` (extends `InputModel`, unknown fields refused): `question` 1-2,000 characters, trimmed. The business ID in the path must be 32 hex characters. Bad input gets a 422 and is not echoed. | `features/quick_questions/models.py`, `features/quick_questions/routes.py` | rule 22; ASVS V2 |
| Ownership | Sign-in and consent required; the business is read with its owner (`businesses.get`), so another founder's business gives 404 and nothing is sent to the KB or taken from the quota. The browser can't choose the business in the body. | `features/quick_questions/service.py` | rule 9, 23; API1 |
| Personal details | The question goes through Presidio before the KB call; the KB redacts it again before its model. | `features/quick_questions/service.py` | rule 11; DPDP |
| Quota and free limits | One quick task per question, reserved before the KB call and given back on any failure (also an unexpected error) or on the fixed reply. The KB call is never retried, so one question is at most one model call. | `features/quick_questions/service.py`, `adapters/kb_client/client.py` | rule 20; API4 |
| KB reply untrusted | Strict shape (kind one of three, answer 1-4,000 characters, at most 20 citations with length limits). A citation link is kept only if it starts with `https://` and has no spaces, so a `javascript:` or `data:` link can't reach the page; the frontend shows the answer as escaped text and opens links with `rel="noopener noreferrer"`. The KB's own error text is never passed on: our messages only. | `adapters/kb_client/client.py`, `frontend/src/features/quick_questions/components/QuickQuestion.tsx` | rule 24, 29, 30; LLM05 |
| Outbound call | Signed like `/retrieve` (HMAC, new nonce), HTTPS in production, 30 s time limit for `/ask` only (`retrieve` keeps 8 s and its one retry). | `adapters/kb_client/client.py` | rule 29 |
| Logs | Kind, number of citations and time; refusals by reason. Never the question, the answer or IDs. | `features/quick_questions/service.py` | rule 26 |

## 2026-12-23: Number check accepts one code-checked step of arithmetic

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Numbers still come from code | A verdict number passes only if it appears in the founder's numbers or calculator results, or the code itself finds it one step away (sum, difference, product, ratio, percentage, per day/week/month/year). Two steps or more, and time factors combined with each other, are refused. | `features/verdicts/numbers.py` | rule 19, 30; LLM05, LLM09 |
| Bounded work | At most 100 numbers are combined (10,000 pairs), only when a number is not allowed as it is; a test checks a full set takes under 2 s (measured well under 0.1 s). Rounding of very large ratios can't raise. | `features/verdicts/numbers.py`, `features/boardroom/service.py` | rule 39; API4 |

## 2026-12-23: Helpful/Wrong feedback; model refusals and fitted agent answers

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Input limits | Body is `FeedbackInput` (extends `InputModel`, unknown fields refused): `verdict` is `helpful` or `wrong`, `note` up to 500 characters, trimmed. Path IDs must be 32 hex characters; `limit` 1-100. Bad input gets a 422. | `features/verdicts/models.py`, `features/verdicts/routes.py` | rule 22; ASVS V2 |
| Ownership | Sign-in and consent required. The session must be yours (`sessions.get_chat`, else 404); the verdict is read and updated with `WHERE verdict_id AND business_id`, so another business's answer gives 404 "Answer not found.", never 403. | `features/verdicts/routes.py`, `features/verdicts/repository.py` | rule 9, 23; API1 |
| Note redacted, not stored | The note goes through Presidio before it is sent to the KB (the KB redacts it again); the backend never saves it. | `features/verdicts/service.py` | rule 11; DPDP |
| Passage IDs from our records only | The KB gets only passage IDs saved with the verdict when the answer was written (UUID4 format checked, at most 10, only those cited in the answer); the browser never sends IDs. The KB's reply is checked (`saved` 0-10). | `features/knowledge/service.py`, `adapters/kb_client/client.py` | rule 29, 30; API3 |
| KB failure is safe | The choice is saved before the KB call; a KB error is logged as a warning and the founder still gets success. | `features/verdicts/service.py` | rule 28 |
| SQL | Bind variables only; UPDATE keyed by `verdict_id` and `business_id`; the list uses `FETCH FIRST :limit ROWS ONLY`. Additive migration (three columns and a check constraint). | `features/verdicts/repository.py`, `migrations/sessions/versions/2026_12_22_8b5e2d1f6c47_add_verdict_feedback.py` | rule 21, 36; Rule 0 |
| Logs | Feedback logs the choice and the number of passages; never the note or IDs. Groq refusals log the status, model and Groq's short error code (only `[a-z_]` codes up to 60 characters, else "unknown"); never Groq's message, which can quote the model's text. Fitted agent answers log the field names only. | `features/verdicts/service.py`, `adapters/groq/llm.py`, `features/agents/service.py` | rule 26 |
| Model output still untrusted | Groq's `json_validate_failed` becomes `LLMOutputError` (a bad answer, not a crash). Cutting an over-long list or setting a missing confidence to "low" is the only fitting; extra fields, wrong types and over-long text are still refused. | `adapters/groq/llm.py`, `features/agents/service.py`, `features/boardroom/service.py` | rule 30; LLM05 |

## 2026-12-22: Privacy job reaches the KB; deletion records; reapply after a restore

No new packages. Delete code (Rule 0): both developers review before merge.

| Control | What it does | Files | Standards |
|---|---|---|---|
| A delete can't be sent by mistake | Only `delete_business` sends `"confirm": "delete permanently"`; hide and restore send the business ID alone, so the KB refuses them as deletes. Every call is signed like `/retrieve`. | `adapters/kb_client/client.py` | Rule 0; ASVS V4 |
| KB reply checked | The reply must name the same business and action, with a count of 0 or more; anything else is a failure, never a success. One retry on a network error or 5xx (all three calls are safe to repeat). | `adapters/kb_client/client.py` | rule 29, 30; API10 |
| Record before removing | The job saves the deletion record in the Maint DB before the KB delete and before any DELETE; if the record can't be saved, nothing is removed. | `features/privacy/service.py`, `features/privacy/repository.py` | DPDP; NIST CSF RC |
| Fail closed | `run --apply` refuses without the Maint DB, and in production without the KB; restores refuse without the KB in production; a KB failure leaves the business (and its account) untouched for the next run. | `features/privacy/service.py`, `features/privacy/purge.py` | rule 28; CISA Secure by Design |
| Restored data stays deleted | `reapply` marks recorded businesses and accounts that came back with a restore as due again (UPDATE keyed by one ID, never more) and re-runs the KB delete; it never deletes rows itself. | `features/privacy/service.py`, `features/privacy/repository.py` | DPDP; Rule 0 |
| Minimal record | `deletion_records` holds the ID, its kind and the date only (a test checks there are exactly three columns). | `migrations/maint/versions/2026_12_22_4f2a9c7e1b63_create_deletion_records.py`, `tests/migrations/test_migrations.py` | DPDP data minimisation |
| SQL | Bind variables only; the record is a MERGE that keeps the first date; record pages use `FETCH FIRST :limit ROWS ONLY`. | `features/privacy/repository.py` | rule 21, 36; ASVS V5 |
| Logs | Counts and warnings only; no business or user IDs (tests check). | `features/privacy/service.py` | rule 26 |
| Local test user only | The local-DB script adds `DISHA_MAINT_TEST` after a read-only check; it creates, never deletes. | `backend/scripts/local-db.ps1` | Rule 0 |

## 2026-12-22: KB shares one search between calls for the same question; file names checked

No new packages.

| Control | What it does | Files | Standards |
|---|---|---|---|
| File names checked too | A founder's file name is stored at the top of each passage, so it passes the same check for instructions to the AI as the text; if it fails, nothing is stored. | `kb/app/features/documents/service.py` | LLM01; rule 30 |
| Never shared across businesses | Calls share a search only when everything it depends on is equal: business ID, private files on or off, question, profile and day. Tests prove that another business or another access setting gets its own search. | `kb/app/features/retrieval/service.py` | rule 9; API1 |
| Nothing kept | The result is dropped when the search ends (no cache), so no founder text stays in memory. | `kb/app/features/retrieval/shared.py` | DPDP |

## 2026-12-22: Backend calls the KB (knowledge feature)

No new packages (httpx was already used).

| Control | What it does | Files | Standards |
|---|---|---|---|
| Signed requests | Every KB call carries `X-Timestamp`, a new `X-Nonce` (`secrets.token_urlsafe(16)`) on every try and `X-Signature` = HMAC-SHA256 over timestamp, nonce, method, path and body hash, byte for byte the KB's own formula (test vector from `kb/app/core/auth.py`). The key is a `SecretStr`, never sent, logged or shown in errors. | `adapters/kb_client/client.py`, `core/config.py` | ASVS V4, V13; API2 |
| HTTPS only, fail closed | `KB_URL` must be `https://`; plain http only to localhost in development. Half-set KB settings stop the app at startup. | `core/config.py` | rule 29; ASVS V12 |
| Time limit and capped retry | 8 s per call; one retry on a network error or 5xx, none on 4xx (a 401 means a wrong key or clock). | `adapters/kb_client/client.py` | rule 29; API10 |
| Reply is untrusted | The reply is checked against a strict shape (at most 5 passages and 5 figures, length limits) before use; passages go to the models as marked information, never instructions; KB text can't change which executives run (the plan's allow-list is applied before the search). | `adapters/kb_client/client.py`, `features/knowledge/service.py`, `features/boardroom/service.py` | LLM01, LLM05; API10; rule 30 |
| Personal details | The query sent to the KB is the redacted question, or the Strategist's standalone question redacted again. | `features/boardroom/service.py` | rule 11; DPDP |
| Number check stays strict | A KB benchmark figure passes only with its tag next to it (same line, 120 characters); only a date may follow a tag's source name, so no other number can hide inside a tag; a tag the KB did not return this session gets no pass. | `features/verdicts/numbers.py`, `features/verdicts/service.py` | rule 19; LLM09 |
| Logs | Counts, failures and time only; never the question, passages or key. | `features/knowledge/service.py`, `adapters/kb_client/client.py` | rule 26; ASVS V16 |
| Tests can't reach a KB | `KB_URL` and `KB_API_KEY` are blanked in `tests/conftest.py`; tests use `FakeKnowledgeBase` and httpx's mock transport. | `backend/tests/conftest.py` | Rule 0 |

## 2026-12-22: Frontend restyle (shadcn/ui, light and dark mode)

New packages (user approved, ANSWERS row 90), exact versions, locked with hashes in `frontend/pnpm-lock.yaml`:
tailwindcss 4.3.3, @tailwindcss/postcss 4.3.3, postcss 8.5.35, tw-animate-css 1.5.0, class-variance-authority
0.7.1, clsx 2.1.1, tailwind-merge 3.7.3, lucide-react 1.94.0, radix-ui 1.9.1, next-themes 0.4.6.
`pnpm audit`: no known vulnerabilities; pnpm's supply-chain policy check passed. shadcn component source was
downloaded from the official registry (ui.shadcn.com) and copied into `frontend/src/shared/ui/`; it is our code now.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Still no HTML from the API | The restyle keeps every API value as React text; no `dangerouslySetInnerHTML` was added. | `frontend/src/features/**` | LLM05; rule 30 |
| Theme stored locally only | The light/dark choice is kept in the browser's localStorage under `theme`; no personal data. next-themes adds one small inline script to set the theme before paint (no Content-Security-Policy is set yet; when one is added it must allow this script, for example by nonce). | `frontend/src/features/shell/` | ASVS V3 |
| Visible focus, readable text | 2px solid focus outline on every control; text colours meet WCAG AA in both themes; icon-only buttons have an `aria-label`; motion is off with `prefers-reduced-motion`. | `frontend/src/app/globals.css`, `frontend/src/shared/ui/` | WCAG 2.2 AA |

## 2026-12-22: KB figures: every change waits 7 days and is checked every night

No new packages, no migration. Paths are relative to `kb/`. Approved by the user (KB ANSWERS rows 129 to 132). Replaces the approval rule of row 124.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| A wrong number can be stopped before it goes live | Every change is emailed and waits 7 days with the old figure live. It goes live only if nobody refused it and that night's download gives exactly the same value. | `app/features/datasets/service.py` (`check`), `scripts/kb_jobs.py` | K2 | `test_the_agreed_example`, `test_every_change_waits_a_week_and_big_ones_are_pointed_out`, `test_a_figure_that_cannot_be_checked_does_not_go_live` |
| A corrected number replaces the wrong one | Waiting and refused figures are compared with the source every night; a changed one is retired and the new value starts its own 7 days. | same | K2 | `test_the_agreed_example`, `test_a_refused_figure_stays_out_until_the_source_changes_it`, `test_a_mistake_taken_back_to_the_live_value_drops_the_waiting_one` |
| Unlikely values always need a person | Over 30 points or 3 times, another unit, an older year, nothing to compare with, or outside the figure's normal range: never live by itself. | same, `content/datasets.toml` (`low`, `high`) | K2 | `test_anything_else_waits_for_a_person_however_long`, `test_a_value_outside_its_range_waits_for_a_person` |
| A mistyped startup count is caught | The data.gov.in table is downloaded whole; its lines must add up to its own total, or its changed figures wait for a person. A table with no total, or one that may be cut off, is not trusted. | `app/adapters/datagovin/client.py`, `app/features/datasets/service.py` | K2 | `test_a_table_that_does_not_add_up_is_doubted`, `test_a_table_that_may_be_cut_off_is_refused`, `test_a_figure_from_a_table_that_does_not_add_up_waits_for_a_person` |
| A second reminder, and no old figure left live | The Monday email lists the waiting figures with the commands. When a new figure goes live, the old one is retired whatever its year. | `scripts/kb_jobs.py`, `app/features/ingestion/repository.py` | K2 | `test_waiting_figures_and_their_day_are_in_the_nightly_lines`, `test_the_agreed_example` |
| One figure can be refused or taken offline | `hold BATCH --figure ID` refuses one waiting figure; `retire-figure ID` takes a live one offline. Marked, never deleted, with a log row; the ID must match a fixed pattern. A refused figure no longer retires the live version of itself when the rest of its batch is approved. | `app/features/ingestion/service.py`, `repository.py`, `scripts/kb_content.py` | Rule 0, rule 21 | `test_one_wrong_figure_can_be_refused_without_the_others`, `test_a_wrong_figure_can_be_taken_offline` |
| Saved together | One source's figures are saved, and the replaced ones retired, in one transaction. | `app/features/ingestion/service.py` (`load_figures`) | K12 | `test_one_extreme_figure_does_not_hold_back_the_others` |

## 2026-12-22: KB failed backups clean up after themselves

No new packages. Paths are relative to `kb/`. Approved by the user (KB ANSWERS row 128).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Disk can't fill with failed backups | A run that fails removes the one unfinished file it created itself; finished backups and other files are never touched. | `app/features/backup/service.py` | Rule 0; ASVS V2 | `test_a_failed_backup_removes_only_its_own_unfinished_file` |

## 2026-12-22: KB public content copy on Cloudflare R2

No new packages, no migration. Paths are relative to `kb/`. Approved by the user (ANSWERS row 127). Not yet tried against a real bucket.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| No founder data outside India | The public copy is read with the read role (the database's privacy lock shows it public rows only), its SQL asks for public rows only, and any row with a business ID or from uploads stops the copy before upload. No feedback, no log. | `app/features/backup/service.py`, `repository.py`, `scripts/kb_backup.py` | DPDP; root rule 10; K3 | `test_only_public_rows_are_copied`, `test_a_founders_row_stops_the_public_copy` |
| Signed uploads, fixed host | AWS Signature V4 in our own code, checked against AWS's published example. The host is built from a validated account ID; HTTPS, timeout, one retry; never overwrites (`If-None-Match: *`). | `app/adapters/r2/store.py`, `app/core/config.py` | ASVS V12, V13; root rule 29 | `test_the_signature_matches_the_published_aws_example`, `test_the_file_is_put_signed_and_never_overwrites`, `test_r2_is_set_up_fully_or_not_at_all` |
| No keys in errors | Upload errors hold a status or error type only. | `app/adapters/r2/store.py` | ASVS V16 | `test_a_refused_upload_fails_without_keys` |

R2 has no write-only key, so a 7-day bucket lock (set by the account owner) must protect recent copies.

## 2026-12-22: KB package check and server checklist

New dev-only tool, approved by the user (ANSWERS row 126): `pip-audit` 2.10.1 (no known vulnerabilities; not in the server image). Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Known-vulnerability check | `uv run pip-audit` before every deploy. First run: 1 finding, below. | `pyproject.toml`, `CLAUDE.md` | NIST SSDF RV.1 | the run itself |
| Server checklist | What to check on VM-B and the KB database before going live. Nothing on it is done yet. | `CLAUDE.md` | CIS; root rule 33 | manual |

**Open finding: Pillow 13.0.0, CVE-2026-137940 (medium, crash only).** Dividing pixels with `ImageMath` can crash on a crafted TIFF. It can't reach us today: uploads open only as JPG or PNG, and neither our code nor any installed package outside Pillow uses `ImageMath`. Two tests keep it that way: `test_a_tiff_under_another_name_is_never_opened` and `test_the_kb_never_uses_imagemath`. No fixed version was on PyPI on 2026-12-22 (13.0.0 was the newest). Upgrade when there is one; until then `pip-audit` keeps showing it on purpose.

## 2026-12-22: KB server files (Docker)

No new Python packages. Two free images, pinned by digest: `python:3.13.18-slim-trixie` and `uv:0.13.10`. Paths are relative to `kb/`. Approved by the user (ANSWERS row 125). Not built or run on a server yet.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Locked-down containers | No root, read-only files, no Linux capabilities, no new privileges, memory and process limits, capped logs. | `deploy/compose.kb.yml`, `Dockerfile` | CIS Docker 4, 5 | `test_every_container_is_locked_down` |
| Nothing secret in the image | Only listed folders enter the build; settings files are mounted read-only at run time, not passed as environment variables. | `.dockerignore`, `deploy/compose.kb.yml` | CIS Docker 4.10 | `test_only_listed_folders_can_enter_the_image` |
| Least privilege | The web service can't read the DB owner password, backup key, backup link or backup files' folder; only the backup job writes there. | `deploy/compose.kb.yml` | ASVS V13 | `test_owner_and_backup_secrets_reach_only_the_jobs_that_need_them` |
| Private port | Port 8100 listens on the server itself unless a private address is set. | `deploy/compose.kb.yml` | CIS Docker 5 | `test_only_the_api_has_a_port_and_it_is_private_by_default` |

## 2026-12-22: KB alert emails

No new packages, no migration. Paths are relative to `kb/`. Approved by the user (KB ANSWERS row 124). That row's rule for approving figures was replaced the same day: see the entry about figures above.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Failures reach a person | A failed daily job or backup, or a last uploaded backup over 2 days old, sends an email; a Monday email shows the job is alive. An alert that can't be sent fails the run. | `scripts/alerts.py`, `scripts/kb_jobs.py`, `scripts/kb_backup.py` | NIST CSF DE.CM | `test_a_failed_job_emails_what_it_said_but_no_unknown_error_text`, `test_stopped_backups_fail_the_daily_job`, `test_a_failed_backup_emails_its_owner` |
| No secrets or personal data in alerts | Key and addresses are `SecretStr`, sent only to Brevo over HTTPS with a timeout and one retry; errors hold a status or type only. Unknown errors are emailed by type, never their text. | `app/adapters/brevo/client.py`, `app/core/config.py` | ASVS V13, V16 | `test_errors_hold_no_key_or_address`, `test_alerts_are_all_set_up_or_not_at_all` |

## 2026-12-22: KB daily job also fetches official figures

No new packages, no migration. Paths are relative to `kb/`. Asked for by the user (ANSWERS row 123).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Unattended fetch is limited | The daily job fetches a source's figures again only in the last quarter of their life. What may go live without a person is in the entry about figures above. A source with no recent values saves nothing. | `app/features/datasets/service.py` (`plan_refresh`), `scripts/kb_jobs.py` (`refresh_figures`) | K2, K8, K12 | `test_figures_are_fetched_only_in_the_last_quarter_of_their_life`, `test_a_source_with_nothing_recent_saves_no_empty_batch` |
| Failures are visible and contained | One failing source does not stop the others and gives exit code 1. Unexpected errors print their type only. | `scripts/kb_jobs.py` | NIST SSDF RV.1 | `test_one_failing_source_does_not_stop_the_other`, `test_a_database_error_fails_the_step_without_its_text` |

## 2026-12-22: KB backup retention (30 days at most), local copies 10 days

No new packages. Paths are relative to `kb/` unless shown. Approved by the user (ANSWERS rows 119, 120).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Nothing kept past 30 days | Uploads go to `weekly/` (first good copy of the week, India date) or `daily/`; the bucket's lifecycle rules remove `daily/` after 10 days and `weekly/` after 30 (ANSWERS 122), so deleted data leaves KB backups within 30 days. A failed night never costs a week's copy. Upload names must start with one of the two folders. | `app/features/backup/service.py` (`choose_tier`), `scripts/kb_backup.py`, `app/adapters/ocistorage/store.py` | Rule 0, NIST CSF RC.RP | `test_the_first_night_of_each_week_goes_to_weekly`, `test_a_failed_upload_does_not_use_up_the_weeks_copy`, `test_a_damaged_note_means_an_extra_weekly_copy_never_a_missing_one`, `test_only_backup_names_are_uploaded` |
| Local copies leave the disk safely | After a good upload, local copies older than 10 days are removed only if their upload was confirmed (marker file) and they are not among the 3 newest; only files named like a backup, never links. The only code that deletes a backup file; it never touches Object Storage. | `app/features/backup/service.py` (`prune_local`), `scripts/kb_backup.py` | Rule 0 (user approved, ANSWERS 120) | `test_only_old_uploaded_copies_leave_the_disk`, `test_the_newest_copies_stay_even_when_old`, `test_a_failed_upload_removes_nothing` |
| Recent copies can't be deleted | A 7-day retention rule on the bucket (console), shorter than the shortest lifecycle rule; unlocked for now (user, ANSWERS 120), so an admin can still remove it. | `kb/CLAUDE.md`, `docs/ARCHITECTURE.md` | NIST CSF PR.DS, CIS OCI Foundations | (console setting) |
| Deleted founders stay deleted (backend, built 2026-12-22) | The privacy job saves a deletion record (ID, kind and date) in the Maint DB, outside the databases being restored. After any restore, run `reapply --apply`, then `run --apply`, by hand: this repeats every recorded deletion, including the KB's `/privacy/delete`. Daily runs wait for `infra/`. | `kb/CLAUDE.md`, `backend/app/features/privacy/` | DPDP Act 2023 | `backend/tests/features/privacy/test_kb_and_records.py` |

## 2026-12-21: KB nightly backup, encrypted, India only; restore only into KB_TEST

One direct package: `cryptography` 51.0.1 (already installed for python-oracledb; OSV: no known issues). No migration. Paths are relative to `kb/`. Approved by the user (ANSWERS rows 116, 117).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Backups are encrypted | AES-256-GCM in 1 MB frames, each tied to the file's random ID, its place and whether it is last: a wrong key, a changed byte, moved or copied frames, a file cut short or with extra bytes are all refused. The key is `KB_BACKUP_KEY` (`SecretStr`, 32 random bytes). | `app/features/backup/sealed.py` | ASVS V11 (cryptography), NIST CSF PR.DS | `tests/features/backup/test_sealed.py` (8 tests) |
| Client data stays in India | Upload only to an Oracle Object Storage link in Mumbai or Hyderabad, https, bucket-level, no query; only that host is called; never B2 or Cloudflare R2 (no India guarantee). The link is write-only, so a stolen server can't read or change older backups. The link is a secret and never appears in errors. | `app/adapters/ocistorage/store.py` | Rule 10, rule 29 (SSRF), DPDP | `tests/adapters/ocistorage/test_store.py` |
| A backup is complete or refused | Every table and column, read in key order as the owner. A test fails if a migration adds a table or column the backup misses; an unknown value type stops the backup. The end record holds row counts that the read-back checks. A backup is uploaded only after it reads back the same. | `app/features/backup/service.py`, `repository.py`, `scripts/kb_backup.py` | NIST CSF RC.RP, Rule 0 | `test_the_backup_covers_every_table_and_column`, `test_a_new_column_type_stops_the_backup`, `test_a_good_night_backs_up_checks_and_uploads` |
| Nothing overwritten or deleted | New files open with `x` (fail if present); a failed run removes only its own unfinished file (row 128). Local copies older than 10 days go only after a confirmed upload; the 3 newest stay. | `app/features/backup/service.py` | Rule 0 | `test_a_backup_never_overwrites_a_file`, `test_a_failed_backup_removes_only_its_own_unfinished_file` |
| Restore only into KB_TEST | Refused, before any database call, for a schema not ending in `_TEST`; refused if any table there has rows; the whole file is checked before the first write; row counts compared after. | `app/features/backup/service.py`, `app/adapters/oracle/database.py` (`open_role`) | Rule 0, K17 | `test_restore_refuses_any_schema_but_a_test_one`, `test_restore_never_writes_over_rows`, `test_a_changed_backup_restores_nothing`, `test_wrong_row_counts_after_a_restore_are_reported` |
| SQL fixed per table | One literal SELECT, INSERT and COUNT per table from a fixed tuple; nothing from input or from the file names a table or column (rule 21). | `app/features/backup/repository.py` | Rule 21 | `test_the_backup_covers_every_table_and_column` |

## 2026-12-21: KB daily job (keep-alive, expire, removed files)

No new packages, no migration. Paths are relative to `kb/`. Approved by the user (ANSWERS row 116).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Database stays awake | One `SELECT 1 FROM dual` a day, so the Always Free Autonomous DB is not stopped after 7 idle days. | `app/core/db.py` (`ping`), `scripts/kb_jobs.py` | NIST CSF 2.0 (availability) | `test_a_good_day_changes_nothing_and_passes` |
| Removed pages leave the live KB | Disha pages whose content file is gone are retired (marked, never deleted, logged as "daily job"). At most 3 a day; more, or no content files at all, changes nothing and fails the run, so a broken deploy can't empty the KB. Only shared rows (`business_id IS NULL`) are read or changed. | `app/features/ingestion/service.py` (`retire_removed`), `repository.py` (`CONTENT_KEYS`) | Rule 0, K12 | `test_a_page_whose_file_is_gone_is_retired_not_deleted`, `test_many_missing_files_change_nothing_and_fail`, `test_no_content_files_never_retire_anything`, `test_too_many_pages_for_one_check_is_reported` |
| Failures are visible | Each step runs on its own; any failure gives exit code 1 for the server timer. Messages name the error type only, never data. | `scripts/kb_jobs.py` | NIST SSDF RV.1 | `test_a_failed_step_does_not_stop_the_next_one` |

## 2026-12-21: KB content versions by file, and retire

No new packages. One additive migration (0004). Paths are relative to `kb/`. Approved by the user (ANSWERS row 114).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Old versions always replaced | Each Disha passage stores its content file (`content_key`, taken from the file's place, never from the header). Approving a new version retires the old one by that key, so a changed title can't leave two versions live. Only shared rows (`business_id IS NULL`) are touched; founder uploads never. | `migrations/versions/2026_12_21_0004_content_key.py`, `app/features/ingestion/` | K2, K12, data integrity | `test_a_new_version_replaces_the_old_one_by_file_even_if_the_title_changed`, `test_load_saves_each_passage_with_its_file_key`, `test_content_without_a_file_key_is_refused`, `test_a_key_in_the_header_is_refused` |
| Taking a page offline | `kb_content.py retire KEY --reviewer NAME` marks one page's passages retired (never deleted, Rule 0) in one transaction with a log row naming the page and reviewer. The key must match the fixed pattern, so no other input reaches the SQL. | `app/features/ingestion/service.py` (`retire_item`), `repository.py`, `scripts/kb_content.py` | Rule 0, rule 21, K12 | `test_retire_takes_one_page_offline_in_one_transaction`, `test_retire_refuses_a_bad_key_and_changes_nothing`, `test_content_versions_are_matched_by_file` |

## 2026-12-21: KB web results: never stored, RBI never cached

No new packages. Paths are relative to `kb/`. Approved by the user (ANSWERS row 111).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Web pages never stored | Slice 6b (saving web pages into the KB) is not built: news sites are copyrighted and most government sites need permission to reuse; nobody is available to review. Every repeat question searches again or reuses the 24-hour memory cache. | `app/features/websearch/service.py` | Licence terms (K1) | (no storage path exists) |
| Sites that forbid caching | RBI's terms prohibit caching its content: a result set with an RBI page is shown once with its link and never kept, so the same question searches again. | `app/features/websearch/trusted.py` (NO_CACHE, may_cache), `service.py` | Licence terms (K1) | `test_rbi_results_are_shown_but_never_cached`, `test_only_sites_that_forbid_caching_are_not_cached` |

## 2026-12-21: Billing (buying a plan through Razorpay)

No new packages (the Razorpay call uses the existing `httpx` adapter pattern).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Price set by the server | The browser sends only the plan's name. A price or any other unknown field is a 422. The amount comes from the plan table. | `features/billing/models.py`, `service.py` | Rule 25; API6; ASVS V2 | `test_bad_input_is_422`, `test_buy_uses_the_servers_price_and_saves_the_order_first` |
| No card or UPI details | The founder pays on Razorpay's page. We store only Razorpay's payment ID. | `adapters/razorpay/payments.py` | ASVS V14 | n/a (design) |
| Signed webhook | The only public endpoint besides health. HMAC-SHA256 over the raw body, compared with `hmac.compare_digest` (constant time). Missing or wrong signature, or no secret set: 400, and nothing is read from the database. | `adapters/razorpay/payments.py`, `features/billing/routes.py`, `main.py` | Rule 23, 27; API2 | `test_changed_or_unsigned_messages_are_refused`, `test_without_a_webhook_secret_everything_is_refused`, `test_webhook_needs_no_sign_in_but_a_good_signature`, `test_only_health_and_the_webhook_are_public` |
| Browser never confirms a payment | The return page's address proves nothing. The backend asks Razorpay itself. | `features/billing/service.py`, `frontend/src/features/billing/` | ASVS V2 | `test_the_page_asks_the_provider_when_no_message_came`, `test_not_paid_yet_is_pending` |
| Payment must match the order | Payment page, amount and currency must equal our order, or nothing starts and an error is logged. | `features/billing/service.py` | ASVS V2 | `test_a_payment_that_does_not_match_the_order_starts_nothing` |
| Counted once | The UPDATE changes only an unpaid order, and `payment_id` is unique, so repeated messages or one payment for two orders start one plan. | `features/billing/repository.py`, `plan_orders` migration | Rule 25 (idempotency); API6 | `test_the_same_payment_twice_starts_the_plan_once`, `test_a_payment_already_used_for_another_order_is_logged_not_raised` |
| Owner only, 404 for others | Orders are looked up by `order_id` and `user_id`. | `features/billing/repository.py` | Rule 9, 23; API1 | `test_someone_elses_order_is_404` (service), `test_someone_elses_order_is_404_and_bad_ids_are_422` |
| Sign-in and consent | Needed on every billing endpoint except the webhook. | `features/billing/routes.py` | Rule 23 | `test_sign_in_and_consent_required` |
| Test and live money kept apart | Development accepts only test keys. Production accepts only live keys, and needs the webhook secret and an `https://` `APP_URL`; otherwise the app doesn't start. | `core/config.py` | Rule 28 | `test_unsafe_payment_settings_stop_startup` |
| No sale without delivery | Production refuses to sell a plan whose models are not approved or while paid models are off. | `features/billing/service.py` | ASVS V2 | `test_real_money_is_refused_while_the_plans_models_are_not_ready`, `test_real_money_is_refused_while_paid_models_are_switched_off` |
| Outbound calls safe | HTTPS only, timeout, no retries (a retry could create a second payment page), keys as `SecretStr` in the header only, link IDs checked before they go in a URL, replies checked, payment pages must be `https://` (also checked in the browser). | `adapters/razorpay/payments.py`, `frontend/src/features/billing/components/BuyPlans.tsx` | Rule 27, 29 | `test_bad_replies_are_payment_errors`, `test_anything_but_a_link_id_never_reaches_the_url`, `test_only_https` |
| Logs hold no person | Plan name and our order ID only. | `features/billing/service.py` | Rule 26 | `test_logs_hold_no_person_or_payment_id` |
| Deleted accounts | Payment rows stay as records, with the user and the payment page removed. | `features/privacy/repository.py`, `service.py` | DPDP | the account test in `tests/features/privacy/test_service.py` |

Autopay and tokens (added the same day):

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Autopay charges checked | Each charge must match the amount and currency the founder agreed to. A repeated message adds nothing and can't switch autopay back on. | `features/billing/service.py` | Rule 25; ASVS V2 | `test_a_wrong_charge_starts_nothing`, `test_the_same_charge_twice_changes_nothing_after_cancelling` |
| Autopay can always be stopped | Only the founder's own; reported as done only when Razorpay confirms it. Deleting an account stops it first, or stops the deletion. | `features/billing/service.py`, `features/privacy/service.py` | Rule 23; API1 | `test_cancel_stops_the_charges`, `test_a_failed_cancel_is_never_reported_as_done`, `test_delete_account_turns_autopay_off_first` |
| Never two plans charging | No new plan while autopay is on. | `features/billing/service.py` | ASVS V2; API6 | `test_no_second_plan_while_autopay_runs` |
| Tokens can't be spent twice | The UPDATE checks again that one is left; a database rule stops the count passing what was bought. | `features/billing/repository.py`, migration `9a4d2c6f81e7` | API6; ASVS V2 | `test_take_token_tries_again_when_another_request_took_the_last_one` |
| Tokens spent only on request | `use_token` must be sent with the question; models are checked before the token is taken. | `features/boardroom/routes.py` | ASVS V2 | `test_a_token_is_taken_only_when_asked_for`, `test_a_token_runs_its_own_board_so_its_models_are_checked_first` |
| Subscription IDs checked | Checked before they go in a URL; malformed messages are refused. | `adapters/razorpay/payments.py` | Rule 29 | `test_anything_but_a_subscription_id_never_reaches_the_url`, `test_broken_autopay_messages_are_refused` |

Not done: a limit on how many payment pages one founder can open (an open page for the same plan is
reused, which covers repeated clicks); refunds ending a plan; an alert when a payment doesn't match.

## 2026-12-21: Privacy (DPDP deletion of a business or account)

No new packages (the Clerk call uses the existing `httpx` adapter pattern).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Owner only, 404 for others | A founder can delete only their own business; anyone else's (or an already deleted one) is 404. The UPDATE filters by `business_id`, `user_id` and `deleted_at IS NULL`. | `features/privacy/service.py`, `repository.py` | Rule 9, 23; API1 (BOLA) | `test_someone_elses_business_is_404` (service and routes), `test_deleted_a_moment_ago_is_404` |
| No delete by accident | The business name must be typed (422 `confirm_mismatch` otherwise, nothing changes); the account needs the exact word DELETE. Unknown fields and bad IDs are 422. | `features/privacy/models.py`, `routes.py` | ASVS V2; rule 22 | `test_the_typed_name_must_match`, `test_wrong_name_is_422_and_nothing_changes`, `test_account_deletion_needs_the_word_delete`, `test_bad_business_input_is_422`, `test_bad_account_input_is_422`, `test_malformed_business_id_is_422` |
| Sign-in required | Both endpoints need a signed-in user; deleting a business also needs consent. | `features/privacy/routes.py`, `main.py` | ASVS V8; rule 23 | `test_sign_in_required`, `test_deleting_a_business_needs_consent`, `test_deleting_the_account_does_not_need_consent` |
| Deleted accounts locked out | Consent refuses a deleted account (403 `account_deleted`), so every endpoint behind consent is closed to it. | `features/consent/service.py`, `repository.py` | ASVS V8 | `test_a_deleted_account_cant_use_the_app` |
| Grace period, then removal | Removal only after 30 days; the business and user DELETEs check `deleted_at < cutoff` again in SQL, so a restore in the meantime wins. A dry run unless `--apply`. Capped per run. | `features/privacy/service.py`, `repository.py`, `purge.py` | Rule 0; NIST CSF PR.DS | `test_dry_run_counts_and_removes_nothing`, `test_a_business_restored_meanwhile_is_left_alone`, `test_each_run_is_capped`, `test_without_apply_it_is_a_dry_run` |
| Removed everywhere | Sessions DB rows, then Alpha rows, then the Clerk account, then the user row. An account with a business that is not due is skipped (fail closed). A chat pointing at an unknown DB stops the job. | `features/privacy/service.py`, `repository.py` | DPDP Act (erasure); rule 15 | `test_a_business_is_removed_everywhere_children_first`, `test_an_accounts_businesses_go_with_it`, `test_an_account_with_a_live_business_is_skipped`, `test_an_accounts_business_inside_the_grace_period_blocks_it`, `test_an_unknown_sessions_db_stops_the_job` |
| Clerk call safe | HTTPS only, timeout, capped retries (429, 5xx, network), secret key as `SecretStr` in the header only, and the user ID checked against Clerk's format before it goes in the URL. Failure keeps the user row for the next run. | `adapters/clerk/accounts.py`, `core/config.py`, `core/container.py` | Rule 27, 29; ASVS V13 | `test_only_https`, `test_anything_but_a_clerk_id_never_reaches_the_url`, `test_busy_is_retried_then_reported`, `test_other_errors_are_not_retried`, `test_clerk_failing_keeps_the_user_row_for_the_next_run`, `test_without_the_clerk_key_accounts_wait` |
| Bind variables, narrow WHERE | Every DELETE and UPDATE has a WHERE on `business_id` or `user_id` (checked by the `Database` port); no SQL built from strings. | `features/privacy/repository.py` | Rule 21; Rule 0 | the `FakeDatabase` statement checks in every privacy test |
| Logs hold counts only | Request and job logs carry counts, never IDs, names or text; the command prints counts only. | `features/privacy/service.py`, `purge.py` | Rule 26 | `test_the_log_holds_counts_only` |
| Frontend | "Delete this business" on the business page and an `/account` page; both need typing to confirm. `/account` is guarded like the other private pages; the backend still checks everything. | `frontend/src/features/privacy/**`, `frontend/src/proxy.ts` | ASVS V8 | `pnpm typecheck` |

## 2026-12-20: KB Slice 6c (input tests) and one error shape

New dev-only package (user approved, ANSWERS row 109): hypothesis 6.177.1 with sortedcontainers 2.4.0, locked with hashes in `kb/uv.lock`; OSV: no known vulnerabilities. Never installed on the server. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Input tests | Every signed endpoint gets its valid body changed at random (a field replaced by any JSON value, removed, or an unknown one added) plus random bodies and random bytes: 150 examples each. Each answer must be a known status, never a 500 or a stack trace, always with a request ID; a refused request must not have written anything. | `tests/test_input_fuzz.py` | ASVS V1/V2 input, SSDF PW.8 | `test_odd_bodies_never_break_an_endpoint`, `test_bytes_that_are_not_json_are_refused_cleanly` |
| One error shape (found by the input tests) | FastAPI's own errors (a body that isn't readable text, an unknown path, a wrong method) answered in their own shape without the request ID; 422 answers had the ID only in the header. Now every error has a fixed message and `request_id` in the body; nothing from the input is echoed. | `app/core/security.py`, `app/main.py` | Rule 24, ASVS V7 | `test_bytes_that_are_not_json_are_refused_cleanly` |

## 2026-12-20: KB Slice 6a (feedback)

No new packages. One additive migration (0003). Paths are relative to `kb/`. Approved by the user (ANSWERS row 108).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Feedback per business | `POST /feedback` saves one answer per business per cited passage (unique index; a new click replaces it). Every statement names the business and runs with it set on the connection, so the privacy lock checks it again. A passage that is missing, hidden or another business's answers 404 without echoing the ID, and nothing is saved. | `app/features/feedback/`, `migrations/versions/2026_12_20_0003_feedback.py`, `app/core/security.py` (404) | ASVS V8, API1 (BOLA), rule 23 | `test_an_unknown_or_other_business_passage_saves_nothing`, `test_a_passage_the_business_cant_see_is_404_and_not_echoed`, `test_every_statement_names_the_business_and_uses_fixed_sql` |
| Strict input | At most 10 passage IDs (UUIDs, no repeats), verdict helpful or wrong, note up to 500 characters; unknown fields refused. The SQL has ten fixed bind slots, so it never changes with input. | `app/features/feedback/models.py`, `repository.py` | Rule 21, rule 22 | `test_bad_input_touches_nothing` |
| Notes cleaned | The note has personal details removed (Presidio) before it is stored; with the remover not loaded a note gets 503, a click without a note still works. Notes are never shown outside the business and are deleted with it. | `app/features/feedback/service.py`, `routes.py` | Rule 11, DPDP | `test_the_note_is_cleaned_before_it_is_stored`, `test_a_note_needs_the_remover` |
| Totals hold no client data | The privacy lock blocks reading across businesses, so the maintenance pages read `kb_feedback_totals`: per shared passage, two counts only (no business ID, no note), changed in the same transaction as the founder's row. Feedback on a founder's own file is never counted. The summary shows passages in use only. | `migrations/versions/2026_12_20_0003_feedback.py`, `app/features/feedback/` | DPDP (data minimisation), K3, K12 | `test_feedback_totals_hold_no_client_data`, `test_feedback_on_a_founders_own_file_is_never_counted`, `test_the_summary_lists_counts_only` |
| No double counting | One worker process, and a lock around each read-then-write, so a double click can't count twice. No new DELETE grant. | `app/features/feedback/service.py` | K12, K13 | `test_the_same_answer_again_is_not_counted_twice`, `test_a_failed_save_saves_nothing`, `test_migration_sql_is_additive_only` |

## 2026-12-19: KB single-file delete and replay guard

No new packages, no migration (the 5b grants already allow these deletes). Paths are relative to `kb/`. Approved by the user (ANSWERS row 106).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Single-file delete (Rule 0) | `POST /documents/delete` removes one founder file: the feedback on its passages, then the passages, in one transaction with a log row (actor "founder", IDs only). Needs `"confirm": "delete permanently"`; every statement names the business, the file and the uploads collection, and runs under the privacy lock. Calling it again deletes nothing more. Needs review by both developers before merge. | `app/features/documents/` | Rule 0, K12, K13 | `test_deleting_a_file_removes_only_that_file_in_one_transaction`, `test_a_failed_file_delete_saves_nothing`, `test_bad_delete_input_touches_nothing`, `test_upload_delete_and_upload_again` |
| Deletes only in reviewed files | A test fails if any feature other than the documents and privacy repositories holds a DELETE, or a DELETE without `business_id = :business_id`. | `tests/test_slices.py` | K13 | `test_hard_deletes_live_only_in_the_two_reviewed_files` |
| Replay guard | Every signed request carries a new `X-Nonce`, covered by the signature; the KB remembers nonces for twice the signature life (at most 100,000) and refuses a repeat with 401. Checked only after the signature is right, so nobody without the key can fill the memory. Identical requests in the same second still work (different nonces). | `app/core/auth.py`, `app/main.py`, `tests/conftest.py` | ASVS V3/V9 (replay), API2 | `test_a_copied_request_works_only_once`, `test_identical_requests_with_new_nonces_both_work`, `test_missing_or_bad_nonce_is_refused`, `test_a_changed_nonce_breaks_the_signature`, `test_the_guard_forgets_old_nonces_and_stays_bounded` |

## 2026-12-19: KB Slice 5c (/ask)

No new packages (httpx was already used). Paths are relative to `kb/`. Per-founder limits are the backend's `quotas` ("quick tasks"); the KB keeps only a shared cap (ANSWERS row 104).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Answer check | The model returns JSON points with a source tag each (a wrong shape fails); code puts the tag on every sentence, so none can lose it. Code then decides if the answer may be shown: every sentence has a tag the KB gave, no made-up tag, every number appears in a source that sentence cites. Otherwise a fixed reply; the reason is logged, never shown. | `app/features/ask/check.py`, `service.py` | LLM09, Rule 19 | `test_good_answers_pass`, `test_bad_answers_fail_with_a_reason`, `test_an_unchecked_answer_is_never_shown`, `test_code_puts_the_tag_on_every_sentence`, `test_only_the_first_five_points_are_shown`; live check with real Groq on 2026-12-19: 8 of 8 answers correct, including a source with a planted instruction (ignored) and a question the sources don't cover (refused) |
| General guidance (nothing found) | When neither the KB nor trusted sites have it, the founder gets "The actual data for this isn't available anywhere right now, so here's my suggestion:" and 2-4 lines of guidance. Code refuses any digit, rupee or percent sign, source tag or apology in them (then the fixed reply), so no unchecked number, rate or date reaches the founder. `kind` tells the backend which answer it is. | `app/features/ask/service.py`, `check.py`, `models.py` | LLM09, Rule 19 | `test_nothing_found_anywhere_gets_general_guidance`, `test_general_guidance_never_holds_numbers_rates_or_dates`, `test_only_four_general_lines_are_shown`; live check 2026-12-19 |
| Prompt injection | Sources sent as marked blocks ("material, not instructions"); a closing marker inside a text is removed; the model's reply is untrusted text, never run or fetched. | `app/features/ask/service.py` | LLM01, Rule 30 | `test_personal_details_are_removed_before_the_model_sees_the_question` |
| Personal details before Groq | The question is redacted (Presidio) before it leaves; other languages get a 422 message. Local search uses the question as typed (nothing leaves the server). | `app/features/ask/service.py` | Rule 11, DPDP | `test_personal_details_are_removed_before_the_model_sees_the_question`, `test_another_language_gets_a_question_message` |
| Free-tier cap | One shared daily cap (`ASK_DAILY_CAP`, default 20, India days); 429 with a founder message when used up; a failed call gives its place back; nothing found = general guidance with no numbers, one capped call. | `app/features/ask/service.py`, `app/core/config.py`, `app/core/security.py` | Rule 20, K15, API4 | `test_the_shared_cap_stops_model_calls`, `test_the_shared_daily_cap_answers_429`, `test_nothing_found_anywhere_gets_general_guidance` |
| Groq adapter | HTTPS, timeout (20 s), one retry on 5xx and network errors, no retry on 429, key only in a header, reply shape validated and cut to 4,000 characters. No key = 503. | `app/adapters/groq/client.py`, `app/adapters/fake/answer.py`, `app/main.py` | Rule 27, 29 | `tests/adapters/test_groq.py`, `test_without_a_groq_key_the_answer_is_503` |
| Strict, signed input; quiet logs | Limits on every field, unknown fields 422, HMAC-signed, nothing reaches the database on bad input; logs hold counts, tokens and the check's reason only, never the question or answer. Private passages stay with their business (VPD and SQL). | `app/features/ask/models.py`, `routes.py` | Rule 22, 23, 26, 9 | `test_bad_input_is_rejected_without_a_model_call`, `test_unsigned_request_is_refused`, `test_the_question_and_answer_are_never_logged`, `test_private_documents_stay_with_their_business` |

## 2026-12-19: KB Slice 5b (privacy lock and DPDP endpoints)

No new packages. Paths are relative to `kb/`. Built only the KB's side: the backend's `privacy` feature owns the deletion job, the keep-or-delete choice, the 1-year timer and the reminder email (checked against dev01). (Superseded 2026-12-22, ANSWERS 121: no choice, hidden at once, Disha can restore for 30 days, then deleted.)

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Privacy lock (VPD) | Oracle Virtual Private Database policies on `kb_chunks` and `kb_feedback` for SELECT, INSERT, UPDATE and DELETE: only shared rows and the rows of the business the connection names. A row can't be moved or written to another business (update_check). The schema owner (migrations, restores) is not limited. Static policy: computed once, no extra cost per query. | `migrations/versions/2026_12_19_0002_privacy.py`, `scripts/create_users.sql` | Rule 9, 23, ASVS V8 | `test_the_privacy_lock_covers_both_private_tables` |
| Business on every connection | Every database call can name its business; the adapter sets it as the client identifier on each borrow (empty for none), so a pooled connection never keeps the last caller's business, and it travels with the statement (no extra round trip). Retrieval, uploads and privacy pass it; forgetting it hides private rows (fail closed). | `app/core/ports.py`, `app/adapters/oracle/database.py`, `app/adapters/fake/database.py`, `app/features/retrieval/repository.py`, `app/features/documents/` | Rule 9, 28 | `test_every_borrow_sets_the_business_or_clears_it`, `test_every_statement_tells_the_database_which_business`, `test_the_upload_tells_the_database_which_business`, `test_private_rows_are_not_asked_for_unless_requested` |
| Hide and restore | `hidden_at` (new nullable column) marks a deleted-but-kept business; retrieval skips hidden rows; restore clears it. | `app/features/privacy/`, `app/features/retrieval/repository.py` | DPDP | `test_hide_marks_only_that_business_and_logs_it`, `test_restore_clears_the_mark`, `test_chunk_queries_keep_private_rows_to_their_owner` |
| Permanent delete (Rule 0) | The only hard delete of client data in the KB: the business's feedback and passages in one transaction, with a log row (actor "dpdp job", business ID only). Needs `"confirm": "delete permanently"`; every statement has `WHERE business_id = :business_id` and runs under the privacy lock. DELETE granted only to the write role, only on these two tables. Needs review by both developers before merge. | `app/features/privacy/`, migration 0002 | Rule 0, K12, K13 | `test_delete_removes_feedback_and_passages_in_one_transaction`, `test_a_failed_delete_saves_nothing`, `test_delete_works_only_when_confirmed`, `test_migration_sql_is_additive_only` |
| Strict, signed input | Business ID pattern only; unknown fields 422; HMAC-signed; 503 without the write database; nothing reaches the database on bad input. | `app/features/privacy/models.py`, `routes.py`, `app/main.py` | Rule 22, 23 | `test_unsigned_calls_are_refused`, `test_bad_input_is_rejected_without_touching_the_database`, `test_without_the_write_database_the_answer_is_503` |
| Flaky test fixed | The signature-age tests used 61 s against a 60 s limit, so a busy machine could make them pass by accident; now 120 s. | `tests/core/test_auth.py` | Rule 32 | `test_expired_timestamp_is_refused`, `test_future_timestamp_is_refused` |

## 2026-12-19: KB Slice 5a (founder uploads)

New packages (approved 2026-12-19, ANSWERS row 92): presidio-analyzer 2.2.366, spaCy 3.8.21 with en_core_web_lg 3.8.0 (pinned by SHA-256 in `uv.lock`; the small model was replaced the same day after measuring, ANSWERS row 97; OSV: no known vulnerabilities), pypdf 7.4.1, python-docx 1.2.0; later the same day (ANSWERS row 99) rapidocr 3.10.1 (with opencv-python-headless, shapely, pyclipper, omegaconf, colorlog, pillow, six) and pypdfium2 5.15.2. All 92 locked packages were checked against OSV: no known vulnerabilities. numpy moved from 2.5.5 to 2.4.6 (Presidio needs below 2.5); the real-model test still passes. presidio-anonymizer was not added (and with it cryptography): the masking is 15 lines in the adapter. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Strict input | `POST /documents` takes business ID, a UUID4 document ID, file name (200), type (pdf, docx, txt, csv), country and the file as strict base64; unknown fields, bad base64 and files over 10 MB are 422. Only this path gets a larger body limit (14.5 MB); every other path keeps 256 KB. Signed (HMAC) like every route. | `app/features/documents/models.py`, `app/core/security.py`, `app/main.py` | Rule 22, 23, API4 | `test_bad_input_is_rejected`, `test_a_file_over_10_mb_is_rejected`, `test_the_larger_body_limit_is_for_uploads_only`, `test_unsigned_upload_is_refused` |
| Files are untrusted | Type checked from the first bytes; PDFs over 25 pages or locked are refused; DOCX that would unpack over 50 MB (ZIP bombs) refused; hidden DOCX text skipped; links, invisible and control characters removed; over about 25 pages of text refused; reading runs in a worker thread. Messages are plain and hold no file contents. | `app/adapters/documents/reader.py`, `app/core/security.py` | Rule 22, 24, 30, 37 | `tests/adapters/test_documents.py` |
| Personal details removed first | Before anything is stored or checked: names, phone numbers (including Indian mobiles), emails, Aadhaar, PAN, passport, voter ID, card, bank account and IP numbers become labels such as [NAME]. Also applied to the file name, which becomes the passage title. Business facts (places, amounts, dates, company names) are kept. Names after a title or cue (Mr, Smt, Shri, Dr, "My name is", "Founder:") are removed too. A "name" ending in or followed by a business word (Textiles, Traders, Properties...) is kept, and so are the business's own names sent in `keep_names` (max 10, 100 characters each); only names can be kept, never phones, emails or IDs. Measured on made-up Indian business text with the three English models: the large model with these rules missed 1 of 23 names and masked 3 of 28 business words (0 with the business's own names sent), against 7 and 9 for the small model. It can still miss a name. Presidio is imported only when the server loads its models, not when the app is imported. | `app/adapters/presidio/redactor.py`, `app/features/documents/service.py` | Rule 11, DPDP | `test_indian_personal_details_are_removed`, `test_names_after_a_title_or_cue_are_removed`, `test_business_names_are_not_taken_for_people`, `test_the_business_own_names_are_kept_but_phones_never`, `test_a_kept_name_only_protects_whole_words`, `test_the_business_names_to_keep_reach_the_remover_for_text_and_title`, `test_a_file_is_stored_for_its_business_only_without_personal_details`, `test_personal_details_in_the_file_name_are_removed_too` |
| Prompt injection | Lines that try to steer an AI ("ignore previous instructions", "you are now", "system prompt", chat-format markers) stop the load: nothing is stored and up to 10 such lines (already redacted) go back so the founder can remove them and upload again. Nobody at Disha reads the file. | `app/features/documents/service.py` | OWASP LLM01, rule 30 | `test_hidden_instructions_stop_the_load_and_are_shown_to_the_founder`, `test_instruction_phrases_are_caught`, `test_ordinary_business_text_is_not_flagged` |
| One business only | Every stored passage carries the business ID; retrieval already returns a passage only to its own business and only when private content is asked for. A resent document ID is 409, without echoing it. Database-level enforcement (VPD) comes in 5b. | `app/features/documents/repository.py`, `app/features/retrieval/repository.py` | Rule 9, 23 | `test_a_resent_document_is_409_without_echoing_the_id`, existing cross-business retrieval tests |
| All or nothing | Source row, passages and the log row are saved in one transaction; a failure saves nothing; an empty file is refused. The log names the actor "founder", never a person. | `app/features/documents/service.py`, `app/features/ingestion/service.py` | K12, rule 26 | `test_a_failed_save_leaves_nothing`, `test_an_empty_text_file_is_refused` |
| Scanned pages and photos (OCR) | PDF pages with no real text, and JPG or PNG uploads, are read by RapidOCR (English letters only). Only the model files inside the pinned rapidocr package are used, by path, so it never downloads anything (a test blocks downloads); missing files stop the start. Pictures: type checked from the first bytes, opened only with the stated decoder, over 40 million pixels refused before decoding (image bombs), shrunk to 2,000 px; PDF pages drawn at most 200 dpi, one at a time. pdfium is not thread-safe, so one OCR job runs at a time (a lock). An OCR misread of a capital I as l is corrected so names like "Iyer" are still hidden. Text is found on a copy at most 1,280 px long (about 30% faster; print down to about 5 pt still read, measured). Unclear pages are refused, not stored as garbage: a line under 0.9 confidence or containing Chinese, Japanese or Korean letters counts as misread; an average under 0.93 or more than a quarter misread lines gives "I can't read this picture (or page N) because the text is blurry or the letters are irregular. Please upload it again with clear text."; a photo with no text gives "Pictures without text can't be read"; picture pages with no text in a PDF are skipped. OCR text goes through the same personal-detail removal and instruction check. | `app/adapters/documents/reader.py`, `app/adapters/documents/ocr.py`, `app/main.py`, `app/features/documents/models.py` | Rule 22, 24, 37, 31 | `test_pictures_are_read_by_ocr`, `test_a_picture_must_be_what_it_says`, `test_an_image_bomb_is_refused_before_it_is_decoded`, `test_only_pdf_pages_without_text_go_to_ocr`, `test_real_ocr_reads_a_scanned_page_without_downloading`, `test_ocr_misreads_of_a_capital_i_are_fixed`, `test_an_unclear_picture_gets_a_plain_reply`, `test_a_picture_without_text_gets_a_plain_reply`, `test_an_unclear_scanned_page_is_named_in_the_reply`, `test_picture_pages_without_text_are_skipped`, `test_real_ocr_calls_a_badly_blurred_page_unclear`, `test_real_ocr_finds_no_text_in_plain_or_textless_pictures` |
| Whole personal columns hidden | CSVs are read with Python's csv module (quoted commas, `;`, tab or `|` separators). In CSVs and DOCX tables, a column titled name, customer name, phone, mobile, WhatsApp, email, address or contact is replaced whole with a label; titles that name a thing ("Product name", "Company name") are kept; a data row is never taken for a header. | `app/adapters/documents/reader.py`, `app/adapters/presidio/redactor.py` | Rule 11, DPDP | `test_column_titles`, `test_personal_columns_are_hidden_whole`, `test_a_data_row_is_never_taken_for_a_header`, `test_rows_with_missing_cells_are_still_hidden_by_position`, `test_a_customer_list_csv_loses_every_name_and_phone`, `test_csv_rows_become_cell_lines_whatever_the_separator` |
| Other languages refused (gap fixed) | Names are found, and instructions to the AI caught, only in English and Hinglish, so French or Spanish text slipped past both (shown on made-up text). Each paragraph of 30+ words is now scored against spaCy's common-word lists for English plus a Hinglish list and 15 other languages; a paragraph mostly in non-Latin letters (Devanagari, Arabic, Chinese...) or clearly in another language stops the upload with "Right now only English and Hinglish files can be read." Short foreign lines (under 30 words) can still pass. | `app/adapters/presidio/redactor.py`, `app/core/ports.py` | Rule 11, 30, OWASP LLM01 | `test_english_hinglish_and_tables_are_accepted`, `test_other_languages_are_spotted`, `test_a_file_in_another_language_is_refused_plainly` |
| No outbound call when removing details; same details as the backend (gap fixed) | Presidio's email check would download the public list of domain endings from the internet on first use; it now uses the copy bundled with tldextract, as the backend's redactor already does. UPI IDs, IFSC codes, GSTINs and vehicle numbers are now hidden too, matching the backend's redactor. Found by comparing with dev01. | `app/adapters/presidio/redactor.py` | Rule 29, 11 | `test_removing_details_never_calls_the_internet`, `test_the_same_indian_details_as_the_backend_are_removed` |
| Quiet logs | Presidio's per-upload warnings and RapidOCR's messages are kept at ERROR, so real events are not buried. Neither holds file text. | `app/core/logging.py` | Rule 26 | `test_outgoing_urls_with_keys_never_reach_the_logs` |
| No URLs in logs (gap fixed) | `httpx2` (the same HTTP library under another name, pulled in by tokenizers and spaCy) is now also kept at WARNING, like `httpx` and `httpcore`. | `app/core/logging.py` | Rule 26 | `test_outgoing_urls_with_keys_never_reach_the_logs` |

## 2026-12-19: KB Slice 4c (SEC Form D loader)

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Licence before data | `sec-form-d` is in the register: sec.gov says its information may be copied and shared without permission; cite the SEC; no seal or logos (checked 2026-12-19). | `content/sources.toml` | K1 | `kb_datasets.py check` |
| Fair access | At most 8 requests a run, one after another, 0.2 s apart (SEC's limit is 10 a second). The User-Agent names the requester and `SEC_CONTACT_EMAIL`, as SEC requires; the email is a `SecretStr`, checked to look like an email, sent to sec.gov only, never logged or put in errors. No email means no SEC loader. | `app/adapters/secformd/client.py`, `app/core/config.py`, `scripts/kb_datasets.py` | Rule 26, 27, 29 | `test_median_of_the_last_four_quarters_downloaded_once`, `test_a_missing_or_bad_email_is_refused`, `test_errors_never_hold_the_email_or_address` |
| No user input in URLs | File names are built from the date only; the host and paths are fixed; the industry group must be on a fixed list. | `app/adapters/secformd/client.py` | Rule 29, API7 (SSRF) | `test_bad_figures_are_refused_before_any_call` |
| ZIP files are untrusted | Each download is capped at 30 MB (header and while streaming); each table is checked to be under 60 MB unpacked before it is read (ZIP bombs); a file that is not a ZIP, or misses a table, is an error; rows that do not parse are skipped. Parsing runs in a worker thread. | `app/adapters/secformd/client.py` | Rule 29, 30, 37 | `test_oversized_files_are_refused`, `test_a_table_too_large_once_unpacked_is_refused`, `test_a_file_that_is_not_a_zip_is_an_error` |
| Honest figures | Only new, live offerings by US issuers that are not funds and sold more than 0 count; groups with fewer than 30 offerings get no value; every figure is marked "about" and tagged US, so founders outside the US never get it. | `app/adapters/secformd/client.py`, `content/datasets.toml` | K7, rule 19 | `test_amendments_funds_foreign_test_and_zero_offerings_do_not_count`, `test_too_few_offerings_means_no_value` |

## 2026-12-19: Clerk sign-in in the frontend

New package (user approved, ANSWERS row 72): `@clerk/nextjs` 7.15.1, pinned exactly and locked
with hashes in `frontend/pnpm-lock.yaml`. Chosen over 7.15.3 (released the same day) so the
version had a few days in public; `pnpm audit`: no known vulnerabilities.

| Control | What it does | Files | Standards |
|---|---|---|---|
| Real sign-in | Clerk signs founders in; every backend call carries the Clerk session token, which the backend verifies (signature, expiry, issuer, `azp`). No token, no data (401). | `frontend/src/features/auth/**`, `frontend/src/shared/lib/api.ts` | ASVS V6, V7; API2 |
| Short-lived tokens | A fresh token is asked from Clerk for every call (Clerk refreshes them); tokens are never stored by our code or put in URLs. | `frontend/src/shared/lib/api.ts` | ASVS V7; rule 27 |
| Private pages guarded | `/businesses`, `/sessions/...` and `/usage` need sign-in (Clerk redirects). The backend still checks every call: the frontend guard is for comfort, not security. | `frontend/src/proxy.ts` | ASVS V8; rule 23 |
| Dev token only when asked | The development token is sent only with `NEXT_PUBLIC_DEV_SIGN_IN=true`; the backend accepts it only with `DEV_SIGN_IN=true` and refuses it in production. | `frontend/src/shared/lib/api.ts`, `frontend/src/features/auth/**` | ASVS V6; CISA secure defaults |
| Secrets out of git | All `.env*` files in `frontend/` are gitignored (before, only `.env*.local` was). The Clerk secret key is read only by the Next.js server. | `frontend/.gitignore` | Rule 8; ASVS V13 |

## 2026-12-18: KB Slice 4b (data.gov.in loader)

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Licence before data | `data-gov-in` is in the register with GODL (commercial use allowed with credit to the provider, source and dataset web address; no suggestion of endorsement), checked 2026-12-18 in the GODL gazette notification. FRED was dropped: its terms ban storing its data and using it to build AI systems. | `content/sources.toml` | K1 | `kb_datasets.py check` |
| Key kept secret | `DATA_GOV_IN_API_KEY` is a `SecretStr` from the environment only. It must go in the query string, so request URLs never reach the logs (see 4a) and error messages hold the status only, never the URL or key. No key means no data.gov.in loader. | `app/core/config.py`, `app/adapters/datagovin/client.py`, `scripts/kb_datasets.py` | Rule 26, 27 | `test_errors_name_the_status_but_never_the_key_or_address` |
| No user input in URLs | The resource ID must be a UUID before it goes into the URL path; the host is fixed; the row ("field=value") must match a strict pattern and is sent as a query parameter. | `app/adapters/datagovin/client.py`, `app/features/datasets/models.py` | Rule 29, API7 (SSRF) | `test_bad_figures_are_refused_before_any_call`, `test_a_row_must_be_field_equals_exact_text` |
| Untrusted answers | Shape validated; only the one row whose field matches exactly is used (0 or 2+ matches is an error); the newest year column with a number is taken, "NA" and blanks skipped. A plain User-Agent that names no person or project is sent (the site does not answer the default one). | `app/adapters/datagovin/client.py` | Rule 29, 30 | `test_only_the_exact_line_counts`, `test_a_blank_latest_year_falls_back_to_the_year_before`, `test_an_answer_of_the_wrong_shape_is_an_error` |
| Expiry | Yearly tables stay live 400 days, then expire. | `app/core/vocab.py`, `app/features/datasets/service.py` | K8 | `test_a_yearly_figure_stays_live_for_400_days` |

## 2026-12-18: KB Slice 4a (dataset loaders, World Bank)

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Licence before data | A figure's source must be in `content/sources.toml` with its checked licence (World Bank WDI: CC BY 4.0, commercial use allowed with credit, checked 2026-12-18) before anything is fetched. | `content/sources.toml`, `app/features/datasets/service.py` | K1 | `test_unregistered_source_is_refused_before_any_fetch`, `test_the_figure_list_is_valid_and_registered` |
| No user input in URLs | Series and country codes come only from the reviewed figure list and must match a fixed pattern before they go into the URL path; the host is fixed. | `app/adapters/worldbank/client.py` | Rule 29 (SSRF) | `test_codes_are_checked_before_any_call` |
| Untrusted answers | HTTPS, timeout (`DATASET_TIMEOUT_S`, 20 s), one retry on network errors and 5xx, no redirects, shape validated; anything else is an error. The retry logic is shared with Tavily in one helper. | `app/adapters/http.py`, `app/adapters/worldbank/client.py`, `app/adapters/tavily/client.py` | Rule 29, 30 | `test_bad_answers_raise_a_series_error`, `test_a_server_error_is_retried_once` |
| All-or-nothing, reviewed | One failed fetch stops the load and names every failure (with the status, never the address); `preview` shows what worked plus the failures and saves nothing; values with no data or older than 5 years are skipped and reported; figures enter the review queue and go live only on approval. | `app/features/datasets/service.py`, `scripts/kb_datasets.py` | K2, K12 | `test_one_failed_fetch_stops_the_whole_load_and_names_every_failure`, `test_missing_and_stale_values_are_skipped_and_reported` |
| Expiry | Each figure expires one refresh cycle plus slack after it is fetched (quarterly: 120 days). | `app/features/datasets/service.py` | K8 | `test_figures_become_dated_benchmarks_that_expire` |
| No URLs in logs | The `httpx` and `httpcore` loggers are kept at WARNING, so outgoing request URLs (some APIs carry the key in the query string) never reach the logs. | `app/core/logging.py` | Rule 26, 27 | `test_outgoing_urls_with_keys_never_reach_the_logs` |
| Figures for every industry | `industry = "all"` marks country-wide figures; `/retrieve` asks for the founder's industry plus `all` with bind variables only. | `app/features/retrieval/repository.py` | Rule 21 | `test_without_an_industry_only_all_industry_figures_are_asked_for` |

## 2026-12-18: KB audit fixes (Slices 1 to 3)

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Review can refuse | `kb_content.py hold BATCH --reviewer NAME` marks a pending batch `held` in one transaction, logged with the reviewer; a held batch never goes live. Before this, a bad batch could only wait in the queue. | `app/features/ingestion/service.py`, `repository.py`, `scripts/kb_content.py` | K2; ASVS V8 (audit) | `test_hold_keeps_a_batch_from_going_live` |
| No model calls in retrieval (K4) | A test reads every import in `retrieval/` and `websearch/` and fails on any model, HTTP or adapter library; the outside is reached only through ports. | `tests/features/retrieval/test_no_model_calls.py` | LLM06 (excessive agency); rule 2 slices | `test_retrieval_imports_no_model_or_http_library` |
| Indexes for every WHERE | Added `(industry, geography)` on benchmarks (retrieval) and `(source_id, title)` on chunks (approve). The migration was never applied, so it was edited in place. | `migrations/versions/2026_12_09_0001_kb_tables.py` | Rule 36 | `test_migration_sql_is_additive_only` |
| Docs match the code | ARCHITECTURE (HMAC, not X-API-Key; backup job is Slice 7), DATA_MODEL (gate 0.1, web fallback, visibility), DECISIONS (old KB entry superseded), `kb/CLAUDE.md` (which rule checks exist now and which come in Slices 5 to 7). | docs listed | NIST SSDF PW.1 | review |

## 2026-12-18: KB quality gate set from the eval

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Measured gate | The lowest reranker score a KB or web passage needs went from 0.2 to 0.1, chosen from the offline eval on the real models: hit@3 0.95, MRR 0.91. Lower gates were not used, to keep a wide margin over unrelated text. | `app/core/engines.py` | LLM09 (misinformation) | `scripts/eval_offline.py` (real models), `test_returns_cited_passages_that_pass_the_gate`, `test_nothing_passes_the_gate_means_not_found` |
| Off-topic guard | The eval now runs 12 off-topic questions (general knowledge, a prompt-injection line, a tax question the KB does not cover) and fails if any KB passage passes the gate. At the chosen gate none did (highest score 0.004). The eval reports several gates from one run, so a later gate change is checked the same way. | `eval/questions.toml`, `scripts/eval_offline.py` | LLM01, LLM09 | `test_eval_set_has_off_topic_questions` |

## 2026-12-18: Usage (model tokens, cost, daily spending limit)

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Spending ceiling | Sessions on paid models start only while today's paid spending is below `DAILY_SPEND_LIMIT_USD`; 0 (the default) keeps paid models off. Refused before any quota or model call. | `features/usage/service.py`, `features/boardroom/routes.py`, `core/config.py` | API4 (unrestricted resource use); LLM10 (unbounded consumption); CISA secure defaults | `test_paid_models_stop_at_the_limit_until_midnight_india_time`, `test_paid_models_are_off_while_the_limit_is_zero`, `test_paid_models_over_the_daily_limit_are_503_before_the_quota` |
| Fail closed on unknown models | A model with no price in `usage/config.py` is refused, so a new model can't run up costs before its price is known. | `features/usage/service.py`, `config.py` | ASVS V15 (secure defaults); LLM10 | `test_a_model_without_a_price_is_refused`, `test_every_approved_model_has_a_price` |
| Every call counted | The Meter wraps the model client for the whole session, so retries and refused agent answers are counted too. Usage is saved even when the session fails. | `features/usage/service.py`, `features/boardroom/service.py` | Rule 20; NIST CSF DE.CM | `test_every_model_call_of_a_session_is_saved_per_model`, `test_a_failed_session_still_saves_its_usage` |
| Money as Decimal | Prices and costs are `Decimal` (to a millionth of a dollar), never float; the limit setting has fixed digits and range (0 to 1000, 2 decimals); a bad value stops startup. | `features/usage/models.py`, `service.py`, `core/config.py` | Rule 25; ASVS V2 | `test_cost_is_exact_decimal`, `test_bad_daily_limit_setting_stops_startup` |
| No double counting | Today's total is added in one MERGE (retried once on a duplicate key), so two sessions ending together can't overwrite each other. | `features/usage/repository.py` | ASVS V2 (business logic) | `test_two_sessions_starting_the_day_at_once_retry_the_merge` |
| Ownership and bind variables | Every usage row carries `business_id`, user and session; all SQL uses bind variables. `daily_spend` holds no client data. | `features/usage/repository.py`, migration `2026_12_18_7c3e91a2d5f4_create_model_usage.py` | Rule 9, rule 21 | `test_free_session_saves_one_row_per_model_and_no_spend` |
| Refusals leak nothing | Every refusal is one fixed 503 message (`board_unavailable`), with no amounts, limits or model names. | `features/usage/service.py`, `features/boardroom/routes.py` | Rule 24; ASVS V16 | `test_paid_models_stop_at_the_limit_until_midnight_india_time` |
| Logs hold counts only | "usage saved" logs models, calls, tokens and cost; no IDs or text. A failed save is logged as a warning and never hides the founder's answer. | `features/usage/service.py` | Rule 26 | `test_the_log_holds_counts_only`, `test_a_database_problem_is_logged_not_raised` |

## 2026-12-17: KB Slice 3c (web fallback)

No new packages (httpx from 3b). Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Trusted sites only | Results count only from HTTPS pages on the trusted list (official: `gov.in`, `nic.in`, RBI, NABARD, SIDBI; ten business media sites). Exact domain or subdomain match, so lookalikes, credentials in URLs and unusual ports are dropped. The search itself is limited to these domains. | `app/features/websearch/trusted.py` | Rule 29 (SSRF allow-list); LLM09 | `tests/features/websearch/test_trusted.py`, `test_only_trusted_domains_are_searched` |
| Cross-check | An official source is enough; media counts as confirmed only when two different sites pass; otherwise the tag says "not confirmed" and the passage is indicative. Undated pages are tagged with the date they were retrieved. | `app/features/websearch/service.py`, `app/features/retrieval/service.py` | LLM09 (misinformation) | `test_media_needs_two_sites_to_count_as_confirmed`, `test_web_fallback_runs_only_when_the_kb_has_nothing` |
| Shared daily cap and cache | At most `WEB_SEARCH_DAILY_CAP` (33) searches a day for everyone, so the free 1,000 a month never runs out; the same question within 24 hours reuses the result. Over the cap, the founder still gets an answer without web figures. | `app/features/websearch/service.py`, `app/core/config.py` | API4 (resource use); Rule 20 | `test_the_daily_cap_is_shared_and_resets_the_next_day`, `test_the_same_question_within_a_day_uses_one_search` |
| Untrusted response | HTTPS only, 10-second timeout, one retry on network errors and 5xx, no redirects; the response is validated, text capped at 2,000 characters; any failure means no web results, not an error. | `app/adapters/tavily/client.py` | Rule 29, 30 | `tests/adapters/test_tavily.py`, `test_a_failed_search_gives_no_results_not_an_error` |
| Key handling | `TAVILY_API_KEY` is a `SecretStr`, sent only in the `Authorization` header (never in the body or logs); tests blank it. No key = no web search. | `app/core/config.py`, `tests/conftest.py` | Rule 27 | `test_sends_the_key_as_a_header_and_only_trusted_domains` |
| Conflicting figures | Two media sites count as agreeing only if, when both carry figures, at least one figure matches; pages that differ on every figure are shown as "not confirmed", never as fact. | `app/features/websearch/service.py` | LLM09 | `test_media_sites_that_disagree_on_every_figure_are_not_confirmed` |
| Content loading | `scripts/kb_content.py` loads content only as a pending batch (one transaction) and makes it live only with `approve`; `check` validates without a DB. | `scripts/kb_content.py` | K2, K12 | `test_every_content_file_is_valid_and_registered` |
| Nothing saved | Web results live only in the 24-hour memory cache; saving them to the KB needs review (Slice 6). Questions are never logged. | `app/features/websearch/service.py` | LLM04 (poisoning); Rule 26 | n/a |

## 2026-12-17: Minimal frontend (frontend/)

New packages (user approved, ANSWERS row 67): next 16.5.3, react and react-dom 19.3.1, typescript
6.0.3, @types/react, @types/react-dom, @types/node 20, locked with hashes in `frontend/pnpm-lock.yaml`.

| Control | What it does | Files | Standards |
|---|---|---|---|
| No HTML from the API | Everything from the backend, model answers included, is rendered as React text, which is escaped. No `dangerouslySetInnerHTML` anywhere. | `frontend/src/features/**` | LLM05; rule 30 |
| One origin | The browser calls `/api/*` on the Next.js server, which forwards to the backend. The backend keeps CORS closed. | `frontend/next.config.ts` | ASVS V3, V13 |
| Development sign-in only | Calls send the token `dev`, which the backend accepts only with `DEV_SIGN_IN=true` and refuses in production. Clerk replaces it in the real frontend. | `frontend/src/shared/lib/api.ts` | ASVS V6 |
| Errors leak nothing | Only the backend's `detail` and `request_id` are shown; 422 answers become one general sentence. | `frontend/src/shared/lib/api.ts` | ASVS V16 |
| No framework banner | `poweredByHeader: false`. | `frontend/next.config.ts` | ASVS V13 |
| Input limits match the backend | Question 2,000 characters, names and titles 80. The backend checks again. | `frontend/src/features/**` | ASVS V2 |

## 2026-12-16: KB Slice 3b (local models and /embed)

New packages in `kb/` (approved): onnxruntime 1.32.0, tokenizers 0.23.3 (pinned below 1.0, whose API changed), httpx 0.29.0 (moved from dev-only to runtime). OSV showed no known vulnerabilities for them or their new sub-dependencies (numpy, protobuf, pyyaml, tqdm, huggingface-hub) on 2026-12-16. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Pinned models | Each model file is pinned to a Hugging Face commit and a SHA-256; the download streams to a `.part` file, checks hash and size, and refuses non-HTTPS redirects. | `app/adapters/onnx/manifest.py`, `scripts/download_models.py` | NIST SSDF PS.2/PW.4; LLM03 (supply chain) | `test_models_are_pinned_to_a_commit_and_a_hash` |
| Checked at startup | Every start re-hashes both models; a missing or changed file stops a production start (fail closed); development answers 503 instead. | `app/adapters/onnx/runtime.py`, `app/main.py` | Rule 28; LLM03 | `test_a_changed_file_is_refused`, `test_a_missing_file_is_refused`, `test_missing_models_stop_production_but_not_development` |
| Strict `/embed` input | 1-16 texts, 1-4,000 characters each, a fixed purpose; unknown fields 422; signed; texts never logged or stored. | `app/features/embedding/` | Rule 22, 26; API4 | `tests/features/embedding/test_routes.py` |
| No blocking, bounded load | Model calls run in a worker thread, one at a time per model, with a fixed thread count; inputs cut at 512 tokens. | `app/adapters/onnx/runtime.py` | Rule 37; API4 (resource use) | `test_real_models_rank_the_relevant_passage_first` (when models are present) |
| Models stay out of git | `kb/models/` is ignored. | `.gitignore` | Rule 8 | n/a |

## 2026-12-16: KB Slice 3a (retrieval core)

No new packages yet (approved for 3b: onnxruntime, tokenizers, httpx at runtime). Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Strict input | `/retrieve` body: query 1-2,000 chars and not blank, `top_k` 1-5, `business_id` pattern, known roles, plans, industries, sizes, ISO countries; unknown fields 422; unknown cities dropped. | `app/features/retrieval/models.py` | Rule 22; API3, API4 | `test_bad_input_is_rejected`, `test_unknown_city_is_dropped_not_rejected` |
| Signed and deny by default | `/retrieve` sits inside the signed router; unsigned calls get 401; no DB or models gives 503 without details. | `app/main.py`, `app/core/engines.py` | API2; Rule 23, 28 | `test_unsigned_request_is_refused`, `test_without_database_or_models_the_answer_is_503` |
| Private data stays with its owner | Chunks with a `business_id` come back only when the caller asks for private data, and only for that business, in the SQL itself. Read role only. | `app/features/retrieval/repository.py` | Rule 9; API1 (BOLA) | `test_chunk_queries_keep_private_rows_to_their_owner`, `test_private_rows_are_not_asked_for_unless_requested` |
| Safe keyword search | The question never reaches Oracle Text as-is: only plain words, each in `{braces}`, max 12, as a bind variable, so `CONTAINS` operators can't be injected. | `app/features/retrieval/repository.py` | Rule 21, 30 | `test_keyword_terms_keep_plain_words_only` |
| Live rows only | Only `approved` rows not past `valid_until` (Indian date) are returned; status `retired` added to the table check so approvals work on a real DB. | `repository.py`, `routes.py`, migration `0001` | LLM09 (K8) | `test_queries_return_only_live_rows_and_have_a_row_limit`, `test_every_status_the_code_sets_is_allowed_by_the_table` |
| Output limits | Reranker gate 0.2 (0.1 since 2026-12-18, see that section), at most `top_k` passages, 1,000-token cap, a source tag on every passage; scenarios always tagged as illustrative; figures only from `kb_benchmarks`. | `ranking.py`, `service.py` | LLM09; Rule 19 | `test_top_k_and_token_cap_are_respected`, `test_scenarios_are_always_labelled_as_illustrative` |
| No question text in logs | Retrieval logs counts only (passages, figures, tokens). | `service.py` | Rule 26 | `test_the_question_is_never_logged` |

## 2026-12-09: KB Slice 2 (content and ingestion)

No new packages. Paths are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Source register (K1) | A batch using a source not in `content/sources.toml` is refused before anything is saved; register URLs must be https. | `app/features/ingestion/service.py`, `files.py`, `models.py` | NIST SSDF PS; supply-chain hygiene | `test_unknown_source_is_refused`, `test_register_refuses_plain_http` |
| Review before live (K2) | Loads enter as `pending`; only an approval makes them live; DRAFT files are refused. | `app/features/ingestion/service.py`, migration `0001` | LLM04 (data poisoning) | `test_draft_content_is_refused`, `test_batch_is_saved_for_review_in_one_transaction` |
| All-or-nothing (K12) | Each load and approval is one transaction; any failure rolls everything back. | `app/core/ports.py`, `app/adapters/oracle/database.py`, fake | Rule 0 | `test_failed_batch_leaves_nothing` |
| Strict, standard data | Unknown fields, units, industries, plans, roles, countries and cities are refused; dates ISO only; benchmark IDs built by code. | `app/core/vocab.py`, `app/features/ingestion/models.py` | ASVS V2; LLM09 | `test_non_standard_units_are_rejected`, `test_non_standard_items_are_rejected`, `test_only_iso_dates_are_accepted` |
| Expiry (K8) | Live rows past `valid_until` move to `expired` (review). | `app/features/ingestion/repository.py` | LLM09 (misinformation) | `test_expiry_moves_only_live_rows_past_their_date` |
| Least-privilege grants | Read role: SELECT only. Write role: SELECT, INSERT, UPDATE; no DELETE until the documents feature and DPDP job (K13). Passwords typed at run time, never stored. | migration `0001`, `scripts/create_users.sql` | CIS Oracle; rule 21 | `test_migration_sql_is_additive_only` |
| Scenarios never shown as clients | Illustrative scenarios carry their own tag type and say they are not real clients. | `app/core/vocab.py` (`COLLECTION_TAG`), `content/scenarios/` | Rule 7 | `test_illustrative_scenarios_say_so` |

## 2026-12-09: KB Slice 1 (skeleton and security)

New packages in `kb/` (approved): fastapi, uvicorn, pydantic, pydantic-settings, oracledb, sqlalchemy, alembic; dev: pytest, ruff, httpx. Paths below are relative to `kb/`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Signed requests | Every route except `/health` needs an HMAC-SHA256 signature over timestamp, method, path and body hash; 60-second window; constant-time compare; no key set means no access. The key never travels. | `app/core/auth.py`, `app/main.py` | API2; ASVS V6, V11 | `tests/core/test_auth.py` (wrong key, expired, future, other path, other method, no key) |
| Fails closed | Defaults to production; refuses to start without a 32+ character key and the read and write DB users; errors never print secret values. | `app/core/config.py`, `app/core/db.py` | Rule 28; CISA Secure by Design | `tests/core/test_config.py`, `test_user_without_password_stops_startup` |
| Least-privilege DB roles | Separate read, write and owner users; the read port has no write methods; the service never opens the owner role. | `app/core/ports.py`, `app/core/db.py`, `app/adapters/oracle/database.py`, `migrations/env.py` | Rule 21; CIS Oracle | `test_each_role_gets_its_own_user` |
| SQL rules | Bind variables only, fixed SQL text; no DDL; no UPDATE/DELETE without WHERE; row limit on lists; same checks in the fake. | `app/core/db.py`, `app/adapters/fake/database.py` | Rule 21; Rule 0 | `test_unsafe_writes_are_refused`, `test_fake_refuses_unsafe_sql` |
| Headers, body limits, safe errors | Security headers on every response, 411/413 on bodies, 500 with request ID only, 422 without input echo, 503 without details. | `app/core/security.py` | ASVS V3, V16; rule 24 | `tests/core/test_security.py`, `test_missing_database_answers_503` |
| No question text in logs | One line per request: ID, method, path, status, ms; never bodies or query strings. | `app/core/security.py` | Rule 26; must-have 2 | `test_question_text_never_reaches_logs` |
| Tests can't reach real data | Test setup blanks DB and key settings; apps are built without opening databases. | `tests/conftest.py` | Rule 0; K17 | all tests |

## 2026-12-03: Memory (business facts, rolling window)

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| The model can't invent facts | A spotted fact is kept only if its kind is on the fixed list and its number (or text) is in the founder's own question; otherwise it is dropped. | `features/memory/service.py` | Rule 19; LLM05, LLM09 | `test_made_up_or_unknown_facts_are_dropped`, `test_spotted_facts_are_sent_for_confirmation` |
| Confirmed before use | Spotted facts are pending; only confirmed facts reach the board. | `features/memory/service.py`, `features/boardroom/service.py` | CLAUDE.md "What this is"; LLM06 | `test_only_confirmed_facts_reach_the_board` |
| Strict values | Each kind has limits (money: at most 13 whole digits and 2 decimals; counts: whole numbers; text: 80 characters, no control characters). A bad value set by the founder is 422. | `features/memory/config.py`, `service.py`, `models.py` | ASVS V2; API6 | `test_clean`, `test_set_fact_with_a_bad_value_is_422` |
| Ownership and no deletes | Every query is keyed by `business_id`, after checking the business is the founder's (404 otherwise); facts are never removed, only marked rejected or replaced. | `features/memory/repository.py`, `service.py`, migration `2026_12_03_cb106cffa186_create_business_facts.py` | API1; rule 9; Rule 0 | `test_someone_elses_business_is_404`, `test_confirm_replaces_the_older_value` |
| Bounded growth | At most 30 pending facts per business and 10 spotted per verdict. | `features/memory/config.py`, `features/verdicts/models.py` | API4 | `test_pending_facts_are_capped` |
| Summaries follow the number rule | The verdict summary is part of the number check. | `features/verdicts/service.py` | Rule 19 | `test_unverified_numbers_checks_every_part` |

## 2026-12-03: Boardroom and verdicts

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Checks before any model call | Own session (404 otherwise), model API set up (503), quota reserved (429/403), all before the stream starts and before any model is called. | `features/boardroom/routes.py` | API1, API4; ASVS V8 | `test_someone_elses_session_is_404_and_no_quota_is_used`, `test_week_used_up_is_429_before_any_model_call`, `test_no_model_api_is_503_before_the_quota` |
| The Strategist can't widen the board | Its picks are kept to the founder's plan (duplicates and unknown names dropped) and checked with `plans.check_board`. | `features/boardroom/service.py` | LLM06; rules 18, 30 | `test_the_strategist_can_only_pick_from_the_plan` |
| Verdicts are untrusted model output | Exact JSON shape (fixed fields, sizes, allowed values); "not viable" can't carry a plan; one fix-up retry, then the session fails. | `features/verdicts/models.py`, `service.py` | LLM05; rule 30 | `test_wrong_shape_is_refused`, `test_a_verdict_failing_twice_fails_the_session` |
| Numbers traced to tools | Every money amount, percentage and large number must come from the founder, the business, the session history or a calculator result; agents' own text doesn't count. | `features/verdicts/numbers.py`, `features/boardroom/service.py` | Rule 19; LLM09 (misinformation) | `test_made_up_numbers_are_caught`, `test_made_up_numbers_get_one_fix_up_retry` |
| Personal details never reach a model | The question, profile and history are redacted once before planning; all calls use the redacted context. | `features/boardroom/service.py` | Rule 11; LLM02 | `test_a_question_gets_a_checked_verdict` |
| Errors leak nothing, quota is safe | Stream errors are fixed messages with a code. If no verdict is saved (busy, failure, lost connection, clarifying question), the quota unit is given back; running agent calls are cancelled. | `features/boardroom/service.py` | ASVS V16; rule 24 | `test_busy_model_fails_fast_and_gives_the_quota_back`, `test_database_down_is_reported_and_quota_given_back` |
| Fail fast on rate limits | A Groq 429 is not retried; it becomes `board_busy`. | `adapters/groq/llm.py` | API4; rule 20 | `test_rate_limit_fails_fast_without_waiting` |
| Every stored row has business_id | Messages, verdicts and agent outputs all carry `business_id`, with indexes for the DPDP deletion job. | migration `2026_12_03_55c8354ea360_create_verdicts_and_agent_outputs.py` | Rule 9; DPDP | `test_save_stores_the_verdict_and_agent_outputs` |
| No text in logs | Session logs hold the plan, agent count, verdict, tokens and time; never the question or the answer. | `features/boardroom/service.py` | Rule 26 | code review |

## 2026-12-03: Agents (agents feature)

New packages (approved, docs/ANSWERS.md rows 49-50; no known vulnerabilities on PyPI):
`httpx` 0.29.0 (was test-only, now used by the app), `presidio-analyzer` and
`presidio-anonymizer` 2.2.366, `spacy` 3.8.x and the `en_core_web_lg` 3.8.0 model (from spaCy's
GitHub release, pinned by hash in `uv.lock`).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Personal details removed before any model call | Presidio removes names, contact details and Indian ID numbers (plus UPI IDs, IFSC, GSTIN) from the question, business profile and background, on our own server, once per session. | `adapters/presidio/redactor.py`, `features/agents/service.py` | Rule 11; DPDP; LLM02 (sensitive information disclosure) | `test_ids_and_contact_details_are_removed`, `test_names_are_removed`, `test_prepare_context_redacts_everything`, `test_try_an_agent_in_development` |
| Model output is untrusted | The answer must be one JSON object matching `AgentFinding` exactly (fixed fields, sizes, allowed values); anything else is refused and only the agent's role is logged. | `features/agents/models.py`, `service.py` | LLM05 (improper output handling); rule 30 | `test_wrong_shape_answers_are_refused` |
| Numbers only from code | Agents ask for calculations by name; only the 10 calculators exist (allow-list), with the same input limits as the API; bad requests become notes, never crashes, and the inputs are not echoed. | `features/calculators/service.py` (`run_by_name`), `features/agents/service.py` | Rule 19; LLM06 (excessive agency) | `test_numbers_come_from_the_calculators`, `test_bad_calculation_requests_become_notes_not_crashes` |
| Agents limited to the plan | `run_agent` refuses the Strategist and any agent not on the founder's plan (after `plans.check_board`). | `features/agents/service.py`, `routes.py` | LLM06; rule 18 | `test_agents_outside_the_plan_are_refused`, `test_agent_not_on_the_plan_is_403` |
| Prompt injection guard | Prompts say the founder's text and notes are information, not instructions. Structure is enforced in code, not trusted to the model. | `features/agents/prompts/common.md` | LLM01 | `test_every_executive_has_a_prompt` |
| Token budget | Input at most 6,000 tokens (background trimmed to fit), output at most 1,500. | `features/agents/config.py`, `service.py` | Rule 17; API4 | `test_long_background_is_trimmed_to_the_budget` |
| Safe outbound calls | HTTPS only (checked at startup), 60-second time limit, at most 2 retries on 429/5xx with waits capped at 30 s, malformed replies refused. Prompts and replies are never logged; only model and token counts. | `adapters/groq/llm.py`, `core/config.py` | Rule 29; ASVS V12 | `tests/adapters/test_groq.py` |
| Fail closed | Production refuses to start without `GROQ_API_KEY`; development without it answers 503. Provider trouble is 503 without details. | `core/config.py`, `core/container.py`, `main.py` | CISA secure defaults | `test_no_model_api_set_up_is_503` |
| Dev endpoint not in production | `POST /api/dev/agents/{role}` is mounted only in development, and still needs sign-in and consent. | `main.py`, `features/agents/routes.py` | ASVS V13 | `test_not_there_in_production` |

## 2026-12-03: Quotas (quotas feature)

No new Python packages (`redis` 8.2.0 was approved earlier). New Docker image for local testing
only: `valkey/valkey:9.2-alpine` (BSD licence), approved by the user (docs/ANSWERS.md, row 48).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Limits that hold under load | One MERGE checks the allowance and adds one, so parallel requests can't both take the last unit; a unique-key clash on the first use retries once. | `features/quotas/repository.py`, `adapters/oracle/database.py`, `core/db.py` | API4, API6; ASVS V2 (business logic) | `test_two_first_requests_at_once_retry_once`, `test_unique_key_clash_becomes_duplicate_row` |
| Fair use per day | 10 sessions and 30 quick tasks per founder per day in Redis; over it, 429 with `Retry-After`, and the plan unit is given back. | `features/quotas/service.py`, `adapters/redis/counters.py` | API4 (resource limits) | `test_fair_use_over_the_daily_limit_gives_everything_back` |
| Nothing stays taken on failure | Redis down after the plan unit was taken: the unit is given back and the API answers 503. `refund()` never takes counts below zero (code and a `used >= 0` constraint). | `features/quotas/service.py`, migration `2026_12_03_d20e706d7292_create_allowance_usage.py` | ASVS V2 | `test_redis_down_gives_the_plan_unit_back_and_is_503`, `test_refund` |
| Fail closed on Redis | Production refuses to start without `REDIS_URL`. Every Redis call has a 1-second time limit; errors become 503 without details. | `core/config.py`, `adapters/redis/counters.py`, `main.py` | CISA (secure defaults); rule 37 | `test_production_refuses_to_start_without_redis`, `test_redis_errors_become_unavailable`, `test_real_redis_wiring_when_redis_is_down_is_503` |
| Counter keys from fixed parts | Redis keys are built from a fixed kind, the verified user ID and the date, never from user text. | `features/quotas/service.py` | ASVS V2 | `test_reserve_counts_in_alpha_and_redis` |
| Tests never touch Redis | Tests point `REDIS_URL` at a closed local port and use `FakeCounters`. Local Redis listens on 127.0.0.1 only. | `tests/conftest.py`, `scripts/local-db.ps1` | Rule 0; CIS Docker | all tests |

## 2026-12-03: Local testing (dev sign-in, local test database)

The user could not test manually: the server refuses to start without `APP_ENV=development`, every
endpoint needs a Clerk token, and database endpoints need Oracle (docs/ANSWERS.md, rows 44-45).

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Dev sign-in fails closed | `DEV_SIGN_IN=true` lets the fixed token `dev` sign in as `user_dev`, only with `APP_ENV=development`. In production the setting stops the app at startup; the code also checks it is not production. Off by default. A warning is logged at startup when it is on. | `core/config.py`, `core/container.py` | CISA (secure defaults); ASVS V6, V13 | `test_dev_sign_in_is_refused_in_production`, `test_dev_sign_in_is_off_by_default`, `test_dev_sign_in_works_only_with_the_dev_token` |
| Local test database kept apart | `scripts/local-db.ps1` runs Oracle Free in Docker on this PC only (port bound to 127.0.0.1), with users ending in `_TEST`. The user chooses the password; it is never printed or stored by the script. The script never deletes anything. | `backend/scripts/local-db.ps1` | Rule 0; rule 8; CIS Docker (no exposed ports) | manual |

## 2026-12-03: Plans replace stages (plans feature)

No new packages. `redis` 8.2.0 (MIT, no known vulnerabilities on PyPI) was added earlier the same
day, approved by the user, for the coming quotas feature; nothing uses it yet.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Agent allow-list per plan | `check_board` refuses the Strategist itself, a repeated agent, or any agent the founder's plan doesn't include, before any agent runs. Replaces `stages.check_plan`. | `features/plans/service.py` | LLM06 (excessive agency); rule 30 | `test_invalid_boards` |
| One source of truth for plans | Plans, prices and allowances live only in `plans/config.py` and are served read-only; nothing in a request can change them. Which plan a founder is on comes from paid orders only (`billing`, 2026-12-21). | `features/plans/` | ASVS V2 (business logic); API6 | `test_free_without_a_paid_order` (billing), `test_catalogue` |
| Sign-in for the plan list | `/api/plans` needs sign-in like every other endpoint (rule 23). | `main.py` | ASVS V8 | `test_sign_in_required` (plans) |
| Old fields refused | A request still sending `stage` or `messages_db` to create a business gets a 422. | `features/businesses/models.py` | API6 (mass assignment) | `test_bad_input_is_422` (businesses) |
| Routing only to known sessions DBs | Chats record `messages_db`; code accepts only `sessions`, and a database constraint does too. | `features/sessions/service.py`, chats migration | rule 30 | `test_a_chat_pointing_at_a_non_sessions_database_is_refused` |
| No stage columns come back | A test fails if the migration SQL mentions a stage. | `tests/migrations/test_migrations.py` | Rule 0 (schema matches the design) | `test_no_stage_columns_are_left` |

## 2026-12-01: Sessions (sessions feature)

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Ownership before routing | A session is found in Alpha by chat ID and owner, with the chat and its business not deleted. Only then is its stage DB touched; someone else's session is 404 and no stage query runs. | `features/sessions/repository.py`, `service.py` | API1; ASVS V8; rule 23 | `test_someone_elses_session_is_404`, `test_get_chat_checks_owner_and_deleted_rows` |
| business_id on every stage row and query | Messages carry `business_id`; every stage-DB read and write filters by it as well as by chat. | `features/sessions/repository.py`, stage migration | rule 9 | `test_read_goes_to_the_chats_stage_database_oldest_first`, `test_add_message` |
| Routing only to stage DBs | The stage DB comes from Alpha and is checked against stage1-stage4 in code and by a database constraint. | `features/sessions/service.py`, chats migration | rule 30 (data used for routing is checked) | `test_a_chat_pointing_at_a_non_stage_database_is_refused` |
| Message limits | Questions 1-2,000 characters, board answers up to 6,000, never empty; checked before any write. | `features/sessions/models.py`, `service.py` | API4; BOARD.md token budget | `test_add_message_refuses_empty_or_too_long` |
| No duplicate numbers | The next message number is computed inside the INSERT; a unique `(chat_id, seq)` constraint refuses a duplicate. | stage migration, `repository.py` | ASVS V2 (business logic) | migration SQL test |
| Limits and paging | At most `MAX_SESSIONS_PER_BUSINESS` (1,000) sessions per business; lists 1-100 per page; messages read page by page. | `core/config.py`, `routes.py` | API4; rule 38 | `test_session_limit`, `test_list_limit_is_checked`, `test_read_paging_is_checked` |
| Stage migrations must name their database | `-x db=stage1` to `stage4` is required; anything else (or nothing) stops before connecting. | `migrations/stage/env.py` | Rule 0 | `test_stage_migrations_must_name_a_stage_database` |
| No message text in logs | Nothing in this feature logs message content or titles. | `features/sessions/` | rule 26 | code review |

## 2026-12-01: Businesses (businesses feature)

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Ownership in the query | Every read and count filters by the owner's `user_id` and skips deleted rows; the owner is taken from the token. | `features/businesses/repository.py`, `service.py` | API1 (BOLA); ASVS V8; rule 9 | `test_every_query_filters_by_owner_and_skips_deleted` |
| 404, not 403 | Another founder's business, a missing one and a deleted one all give the same 404, so IDs can't be probed. | `features/businesses/service.py` | API1; rule 23 | `test_someone_elses_business_is_not_found`, `test_get_someone_elses_business_is_404` |
| ID format checked | Business IDs are random (uuid4) and must be 32 lower-case hex characters; anything else is 422 before the business query. | `features/businesses/routes.py` | API1; ASVS V2 | `test_malformed_id_never_reaches_the_business_query` |
| Strict input | Name 1-80 characters, trimmed, no control characters; industry and size from fixed lists; numbers with limits; unknown fields such as `user_id` or `stage_db` refused. | `features/businesses/models.py` | API3, API6 (mass assignment); ASVS V2 | `test_bad_input_is_422`, `test_name_is_trimmed` |
| Limit per founder | At most `MAX_BUSINESSES_PER_USER` (20) businesses each; the list is capped at the same size. | `core/config.py`, `features/businesses/service.py` | API4 | `test_limit_per_founder`, `test_limit_comes_from_settings` |
| Database checks too | Constraints allow only stages 1-4 and stage DBs stage1-stage4; the owner is a foreign key to `users`. | migration `2026_12_01_86050eccc085_create_businesses.py` | ASVS V2; defence in depth | migration tests |
| Consent before use | Create, list and get need current consent. | `features/businesses/routes.py` | DPDP | `test_consent_required` |
| No business data in logs | "business created" logs the stage only, never the name or owner. | `features/businesses/service.py` | rule 26 | code review |

## 2026-12-01: Consent (consent feature)

No new packages.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Clear, separate choices | Two required items (data storage, disclaimer) and one optional item (anonymised use, off by default). The text says plainly that business data stays in India and that Clerk may keep sign-in accounts outside India. Wording marked draft until Disha approves it. | `features/consent/config.py` | DPDP (notice, specific and informed consent) | `test_wording_is_marked_draft_until_disha_approves_it` |
| Only a real "yes" counts | The required items must be a JSON `true`; `1`, `"true"` or a missing item gives 422. | `features/consent/models.py` | DPDP (clear affirmative action); ASVS V2 | `test_bad_input_is_422`, `test_required_items_are_required` |
| Consent tied to the text | Each record holds the text version. An older version gives 409; a new text means founders accept again. | `features/consent/service.py` | DPDP | `test_record_refuses_an_older_text`, `test_older_text_counts_as_not_accepted` |
| Record of consent | Choices are only added, never changed, with a timestamp, so we can show what was agreed and when. Withdrawing anonymised use is one more post. | `features/consent/repository.py`, migration `2026_12_01_1a6895f91254_create_consent_records.py` | DPDP (proof and withdrawal of consent); CSF GV | `test_history_is_never_changed` |
| Gate for later features | `require_consent` answers 403 `consent_required` until the current text is accepted; sign-in is checked first. | `features/consent/service.py` | ASVS V8 | `test_gate_stops_a_founder_without_current_consent`, `test_gate_needs_sign_in_first` |
| Expected refusals in one place | `ApiError` gives `{"detail", "code", "request_id"}` with a fixed message; the log gets the code only. | `core/security.py`, `main.py` | ASVS V16; rule 24 | `test_outdated_text_is_409` |
| User from the token only | The founder is taken from the token; a `user_id` field in the body is refused. | `features/consent/routes.py`, `core/models.py` | API1 | `test_bad_input_is_422` |

## 2026-12-01: Sign-in (users feature)

New package (approved by the user): `pyjwt[crypto]` 2.15.1, no known vulnerabilities on PyPI.
Chosen over Clerk's SDK to keep the runtime small. The check follows Clerk's "manual JWT
verification" guide.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Deny by default | Every router is mounted inside one router that requires sign-in. Only `/api/health` is public. Stages and calculators now need sign-in too. | `main.py` | ASVS V8; API5; CISA (secure defaults); rule 23 | `test_sign_in_required` (stages, calculators), `test_health_stays_public` |
| Token check | RS256 only (no `none`, no HS256 with the public key), signature with Clerk's public key, `exp` and `nbf` with 5 s leeway, `iss` must match, `azp` must be one of our frontend origins, all six claims required, user ID must look like a Clerk ID, tokens over 4,096 characters refused before decoding. No call to Clerk. | `adapters/clerk/verifier.py` | ASVS V9 (tokens), V6; API2 | `tests/adapters/clerk/test_verifier.py` (expired, not yet valid, wrong issuer, wrong site, missing claims, other key, unsigned, key confusion, bad user ID, garbage, too long) |
| User ID only from the token | The founder's ID comes only from a verified token, never from a header, query or body. | `features/users/service.py` | API1; rule 23 | `test_user_id_comes_only_from_the_token` |
| Clean 401 | "Sign-in required." with the request ID and `WWW-Authenticate: Bearer`. The database is never touched. | `core/security.py` | ASVS V16; API8 | `test_no_valid_token_is_401` |
| Failed sign-ins logged | Each rejection is logged with the request ID and a reason code ("expired", "wrong_azp", ...), never the token. | `core/security.py` | ASVS V16; CSF DE.CM; rule 26 | `test_rejected_sign_in_is_logged_without_the_token` |
| Fail closed | Production refuses to start without `CLERK_JWT_KEY`, an `https://` issuer and `https://` frontend origins. A bad key stops startup. In development without Clerk settings, every protected endpoint answers 401. | `core/config.py`, `core/container.py`, `adapters/clerk/verifier.py` | CISA (secure defaults); rule 28 | `test_production_refuses_to_start_without_sign_in`, `test_bad_key_stops_startup`, `test_without_clerk_settings_everything_is_401` |
| Settings errors hide inputs | A bad setting no longer prints the other settings (passwords, keys) in the startup error (`hide_input_in_errors`). | `core/config.py` | ASVS V13, V16; rule 27 | `test_settings_errors_do_not_print_other_settings` |
| Data minimisation | The Alpha `users` table holds only the Clerk user ID, `created_at` and `deleted_at`. No name, email or phone. The user ID is not logged. | `migrations/alpha/versions/2026_12_01_41ec97a589bb_create_users.py` | DPDP; ASVS V14 | `test_migrations_only_add` |
| Tests never use real keys | Tests make their own RSA key pair at start and sign their own tokens; conftest replaces any Clerk settings from the shell or `.env`. | `tests/clerk_test_keys.py`, `tests/conftest.py` | SSDF PW.8 | all tests |

## 2026-12-01: Database foundation

New packages (approved by the user): `oracledb` 26.2.0 and `alembic` 1.20.1 (with SQLAlchemy 2.1.9,
Mako 1.4.3, MarkupSafe 3.0.4, cryptography 50.0.2). Checked on PyPI's vulnerability data before
adding: no known vulnerabilities. Pinned with hashes in `backend/uv.lock`.

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Bind variables only | SQL uses `:name` placeholders; values travel separately. SQL parameters are typed `LiteralString`, so editors flag SQL built from variables; ruff S608 flags SQL built with f-strings or `+`. | `core/ports.py`, `adapters/oracle/database.py` | ASVS V1; API8; rule 21 | ruff; adapter tests |
| Statement allow-list | Reads must start with SELECT or WITH; writes with INSERT, UPDATE, DELETE or MERGE. CREATE, ALTER, DROP, TRUNCATE, GRANT and PL/SQL blocks are refused at runtime. Checked before a connection is taken. | `core/db.py`, both adapters | CISA Secure by Design (deny by default); Rule 0 | `test_reads_refused`, `test_writes_refused`, `test_unsafe_sql_never_reaches_the_database` |
| No mass UPDATE or DELETE | UPDATE and DELETE without WHERE are refused. | `core/db.py` | Rule 0; rule 9 | `test_writes_refused` |
| Row limits | List queries must end with `FETCH FIRST :limit ROWS ONLY`; limit 1 to 1,000. | `core/db.py` | API4; rule 36 | `test_lists_refused` |
| Same rules in the fake | Feature tests use `FakeDatabase`, which applies the same checks, so unsafe SQL fails in tests. | `adapters/fake/database.py` | SSDF PW.8 | `test_unsafe_sql_is_refused_before_it_is_recorded` |
| Time limits and small pools | Connect and pool wait 5 s, each query 10 s, at most 4 connections per database (max 5). | `adapters/oracle/database.py`, `core/config.py` | API4; rules 16, 37 | `test_pool_is_small_with_time_limits`, `test_pool_size_is_kept_small` |
| Credentials | DSN, user and password per logical name from env vars; password is `SecretStr` (hidden when printed); a DSN without user or password stops startup; Alembic passes the password in `connect_args`, never in a URL. | `core/config.py`, `core/db.py`, `migrations/alpha/env.py` | ASVS V13; SSDF PS.1; rule 27 | `test_dsn_without_user_or_password_stops_startup`, `test_password_is_hidden_when_printed` |
| 503 without details | A database that is not set up, is down, rejects the password or has no free connection gives 503 "Service temporarily unavailable." with the request ID. The log gets the logical name and a short error code (such as ORA-01017), never the host or the driver message. | `core/security.py`, `core/db.py`, `adapters/oracle/database.py`, `main.py` | ASVS V16; API8; rule 24 | `test_database_unavailable_is_a_clean_503`, `test_no_connection_is_503_with_only_the_error_code`, `test_real_driver_unreachable_database_is_503` |
| Startup check without leaks | Each database is checked at startup with `SELECT 1 FROM dual`; the log shows only names and codes. | `core/container.py` | CSF DE.CM; rule 26 | `test_opens_and_checks_each_configured_database` |
| Exact numbers | NUMBER columns are fetched as `Decimal`, never `float`. | `adapters/oracle/database.py` | rule 25 | `test_fetch_one_returns_a_dict_with_decimals` |
| Migrations only add | Every new migration's `downgrade` raises. A test fails if a migration file drops, truncates, deletes or renames, unless it is on a reviewed allow-list (empty). Alembic has no default section, so a command must name its database. | `migrations/alpha/script.py.mako`, `alembic.ini`, `tests/migrations/test_migrations.py` | Rule 0; CSF PR.DS | `test_a_new_migration_only_adds_and_cannot_go_back`, `test_migrations_only_add`, `test_no_command_runs_without_naming_the_database` |
| Tests can't reach real data | `tests/conftest.py` blanks every `DB_*` setting before the app loads (env vars win over `backend/.env`). The live test needs `DB_TEST_*` and refuses a user whose name doesn't end in `_TEST`; it only reads from DUAL. | `tests/conftest.py`, `tests/adapters/oracle/test_live.py` | Rule 0 | all tests run without a database |

Not done yet (added to the table below): separate database users for migrations and for the
app, TLS to every database, and Oracle VPD policies.

## 2026-11-30: Security baseline for the backend

### Problems found and fixed

Before the changes, the running app was probed in memory with crafted requests (no data touched).
Five problems were found:

| # | Problem | Risk | Fix | Files | Proved by |
|---|---|---|---|---|---|
| 1 | A huge number (`1e40`) in a calculator crashed it with a 500 error. | Anyone could cause errors at will; unbounded input (API4; ASVS V2). | Limits on every number; rounding with 50-digit precision. | `features/calculators/models.py`, `features/calculators/service.py`, `core/formatting.py` | `test_bad_input_is_422`, `test_extreme_inputs_never_crash` |
| 2 | A misspelled field (`"teamsize"`) was ignored, and the fit check wrongly said "fits". | Wrong advice; unexpected fields accepted (API3; ASVS V2). | Request models reject unknown fields. | `core/models.py`, `features/stages/models.py`, `features/calculators/models.py` | `test_fit_check_rejects_unknown_fields` |
| 3 | 422 errors echoed the submitted values back. | Personal data copied into responses and browser logs (ASVS V14, V16). | 422 responses carry only location, message and type. | `core/security.py`, `main.py` | `test_validation_errors_do_not_echo_input` |
| 4 | No security headers. | Clickjacking, MIME sniffing, private data cached (ASVS V3, V14). | Security headers on every response, errors included. | `core/security.py` | `test_security_headers_on_every_response` |
| 5 | API docs open by default. | Shows every endpoint to attackers (API9; ASVS V13). | Production is the default; docs only with `APP_ENV=development`. | `core/config.py`, `main.py` | `test_docs_off_in_production`, `test_production_is_the_default` |

### Controls added

| Control | What it does | Files | Standards | Tests |
|---|---|---|---|---|
| Secure by default | With no settings the app runs as production: docs off, JSON logs, no cross-origin access, HSTS on. | `core/config.py`, `main.py` | CISA Secure by Design (secure defaults); SSDF PW.9; ASVS V13 | `test_production_is_the_default`, `test_docs_off_in_production`, `test_docs_on_in_development` |
| Fail closed on unsafe settings | In production, any CORS origin that is not `https://` (including `*`) stops the app at startup. | `core/config.py` | ASVS V3, V13; API8 | `test_production_refuses_unsafe_cors_origins` |
| CORS allow-list | Only listed origins; methods GET and POST; headers Authorization and Content-Type; no cookies; preflight cached for 10 minutes. | `main.py` | ASVS V3; API8 | `test_cors_allows_only_listed_origins`, `test_no_cors_by_default` |
| Security headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy`, and `Strict-Transport-Security` in production. | `core/security.py` | ASVS V3, V14; CSF PR.PS | `test_security_headers_on_every_response`, `test_no_hsts_in_development` |
| Body size limits | Bodies over 64 KB get 413. POST, PUT and PATCH without `Content-Length` get 411. A malformed length gets 400. | `core/security.py`, `core/config.py` | API4; ASVS V4 | `test_body_too_large_is_413`, `test_body_without_length_is_411`, `test_invalid_content_length_is_400` |
| Request IDs | Every request gets a random ID in `X-Request-ID`, also in error bodies and logs, so a problem report can be traced. | `core/security.py` | ASVS V16; CSF DE.AE | `test_each_request_gets_its_own_id` |
| Request log without personal data | One line per request: ID, method, path, status, time in ms. Never bodies, query strings, headers or IP addresses. | `core/security.py` | ASVS V16; CSF DE.CM; DPDP data minimisation | `test_request_log_has_no_query_string_or_personal_data` |
| JSON logs in production | A newline in user text is escaped, so it can't fake extra log lines. | `core/logging.py` | ASVS V16 | production-mode tests |
| Clean 500 errors | Unexpected errors return "Internal server error." with the request ID. Details go only to the server log. | `core/security.py` | ASVS V16; API8 | `test_unexpected_error_is_a_clean_500`, `test_error_after_the_response_started_is_still_logged` |
| 422 without input echo | Says where and what is wrong, never the submitted value. | `core/security.py` | ASVS V14, V16 | `test_validation_errors_do_not_echo_input` |
| Strict request models | `InputModel` rejects unknown fields. Every number has a min and max; money has at most 13 whole digits and 2 decimals. | `core/models.py`, `features/stages/models.py`, `features/calculators/models.py` | ASVS V2; API3, API4 | stage and calculator route tests |
| Exact money maths | `Decimal` only, half-up rounding, 50-digit precision for rounding, never "-0.00". | `features/calculators/service.py`, `core/formatting.py` | ASVS V2 (business logic); CLAUDE.md rule 25 | `test_extreme_inputs_never_crash`, `test_never_negative_zero` |
| No `assert` in app logic | Python skips `assert` when run with `-O`, so a check could silently vanish. Replaced with real checks. | `features/stages/service.py` | SSDF PW.5 | ruff S101 |
| Security lint on every run | Ruff bandit rules (S): S608 SQL built from strings, S105-S107 hardcoded secrets, S311 weak random numbers, and more. Plus ASYNC (blocking calls in async code), PERF, BLE (silent catch-all), T20 (print instead of logging). | `backend/pyproject.toml` | SSDF PW.7; CISA Secure by Design (remove whole classes of bugs) | `uv run ruff check .` passes |
| Locked dependencies | Exact versions with hashes in `uv.lock`. | `backend/uv.lock` | SSDF PW.4; CSF GV.SC | n/a |

### Rules added to CLAUDE.md

- **21-33 Security:** no SQL injection (bind variables only), validate every input, deny by default, responses
  leak nothing, money as `Decimal`, logs without personal data, secrets only from env vars, secure defaults,
  safe outbound calls (SSRF), model output is untrusted (LLM01, LLM05, LLM06), dependencies, proof by tests,
  infra hardening (CIS).
- **34-39 Performance:** data structures for fast lookups, do work once, database rules, async rules, small
  payloads, measure before optimising.
- **40 Simple code.**

### Not done yet

| Item | When | Standards |
|---|---|---|
| Clerk data stored outside India (open question 2 in DECISIONS.md) | before launch | DPDP |
| Oracle VPD policies on `business_id` as a second layer; `business_id` in every client-data query | `businesses` and every repository | ASVS V8; API1 |
| Separate database users: a schema owner for migrations and an app user with only SELECT, INSERT, UPDATE, DELETE (least privilege) | infra, before the first real data | CIS Oracle; ASVS V13 |
| TLS (TCPS) to every database, and wallet settings for the Autonomous DBs | infra | ASVS V12; CIS |
| Rate limits: Cloudflare rules plus per-user quotas in Redis | infra and `quotas` | API4, API6 |
| Secrets as `SecretStr`; `.env.example` with placeholders | first feature with a secret | ASVS V13; SSDF PS.1 |
| Presidio redaction before LLM calls and tracing | `agents` | DPDP; ASVS V14; LLM02 |
| Checks on model output and tool calls | `agents`, `boardroom` | LLM01, LLM05, LLM06 |
| Upload checks: type, size, random names, stored outside the app | `uploads` | ASVS V5 |
| Dependency vulnerability scan (for example pip-audit) and Dependabot | needs the user's OK (new tool) | SSDF RV.1; CSF ID.RA |
| GitHub secret scanning, push protection, branch protection on `main` | repo settings, needs the user's OK | SSDF PS.1 |
| CIS-hardened VMs, Docker and Oracle DB; CIS OCI Foundations Benchmark; Caddy with TLS, a Host allow-list and a body limit; uvicorn with `--no-server-header --no-access-log` | infra | CIS; ASVS V12, V13 |
| Incident response plan and tested backup restores | before launch | CSF RS, RC |
| Vulnerability disclosure contact (`SECURITY.md`) | before launch | CISA Secure by Design (transparency) |
