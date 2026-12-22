# Security updates

What has been done for security, in which file, and why. Newest first. Add to this file in the same change
as any security work (CLAUDE.md rules 21-33). File paths are relative to `backend/app/` unless shown in full.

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
