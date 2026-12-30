# Data model

Identity, plans and routing live in **Alpha**. Advisory data lives in the **sessions DB** (one for now;
more with the same schema if it fills, docs/ANSWERS.md row 41). Knowledge lives in **KB**. Ops data lives
in **Maintenance** (structure to be finalised; its first table is `deletion_records`, below).
Where each DB physically runs: [ARCHITECTURE.md](ARCHITECTURE.md#logical-databases).

**Times are UTC.** The Oracle adapter sets every connection to UTC and converts times both ways
(`adapters/oracle/database.py`). Every database server must also run on UTC, because `SYSTIMESTAMP`
defaults use its clock (the Docker image already does).

Stages were removed on 2026-12-03. The `businesses` and `chats` migrations were rewritten without stage
columns (docs/ANSWERS.md row 42); no database had run them.

## Alpha DB

```
users          (user_id PK = Clerk user ID, created_at, deleted_at, last_seen_on)   built; name, email,
                phone stay in Clerk; last_seen_on (DATE, India day) is written at most once a day,
                for daily active founders on the admin overview; index ix_users_last_seen (2026-12-24)
consent_records (record_id PK, user_id FK, version, anonymised_use, created_at)   built; rows only added
businesses     (business_id PK, user_id FK, name, industry, business_size, team_size, capital_inr,
                users_count, paying_users, created_at, updated_at, deleted_at)
                built; team_size includes founders; profile_json later
chats          (chat_id PK, business_id FK, user_id FK, messages_db, title, created_at, last_active_at,
                deleted_at)   built; messages_db is today always "sessions"
business_facts (fact_id PK, business_id FK, kind, value, status, source_chat_id, created_at,
                decided_at)   built; status pending|confirmed|rejected|replaced (replaces the
                planned pending_facts)
documents      (document_id PK = UUID4 with dashes, business_id FK, file_name, kind, size_bytes,
                status, passages, flagged_json, message, created_at, finished_at)   built 2026-12-23
                (uploads); status reading|loaded|needs_changes|failed; kind pdf|docx|txt|csv|jpg|png;
                flagged_json is ASCII JSON up to 4,000 characters; message (300 characters) is
                the KB's reason when it could not read the file; index (business_id, created_at).
                The file itself is not kept: the KB holds its passages, private to the business
call_requests  (request_id PK, business_id FK, user_id FK, note, status, period_start, created_at,
                closed_at)   built 2026-12-24 (consultant); status requested|done|cancelled; note
                up to 500 characters; period_start is the allowance period the included call came
                from, so a cancel gives it back there; no phone or email (Disha reads the sign-in
                email from Clerk); index (business_id, created_at); index (status, created_at)
                for the admin Calls queue (2026-12-24); done is set by Disha in the admin Calls
                queue, cancelled by the founder or Disha (the call then goes back)
decisions      (decision_id PK, business_id FK, chat_id, text, follow_up_on, outcome)
admin_activity (activity_id PK, admin_user_id, action, subject_user_id, created_at)   built 2026-12-24
                (admin slice 1); action listed_founders|searched_founders|viewed_founder|
                checked_payment (slice 2), and marked_call_done|cancelled_call|restored_business|
                restored_account allowed for slices 3 and 4 (migration 5b9e1f3c7d20); the
                search text is never stored; subject_user_id is the founder viewed (NULL once their
                account is purged); no FK, so a founder's rows never block their deletion; indexes
                on created_at and subject_user_id. The admin Deletions page (slice 4, 2026-12-25)
                adds no table: it reads users and businesses by deleted_at (indexes
                ix_users_deleted, ix_businesses_deleted)
```

```
allowance_usage (user_id FK, kind, period_start, used, carried_in)   built; PK (user_id, kind,
                period_start); kind board_session|deep_research|quick_task|call ('call' added
                2026-12-24 by dropping and re-adding the check constraint, ANSWERS 116;
                quick_task is no longer written since 2026-12-25 but stays allowed so old rows
                keep passing); Free periods start Monday, India time; carried_in (2026-12-25,
                migration 2c9f4a7e1b63, NOT NULL DEFAULT 0, check 0-100) = Pro sessions carried
                over from the month before, saved at the period's first session (ANSWERS 144)
model_usage    (usage_id PK, user_id FK, business_id FK, chat_id FK, kind, model, calls,
                input_tokens, output_tokens, cost_usd, created_at)   built; one row per session and
                model; cost_usd NUMBER(12,6), NULL only if a model had no price; index
                (business_id, created_at); the DPDP deletion job must include it
daily_spend    (spend_day PK, cost_usd)   built; paid-model spending per India-time day, all
                founders together (no client data), for DAILY_SPEND_LIMIT_USD
plan_orders    (order_id PK, user_id FK, plan, tokens, tokens_used, amount_paise, college_code, status,
                link_id, link_url, link_expires_at, payment_id UNIQUE, subscription_id FK, created_at,
                paid_at, plan_ends_at)   built; one row per payment, status created|paid; index
                (user_id, status, plan_ends_at). tokens = 0: a plan, or one month of autopay when
                subscription_id is set. tokens > 0: tokens that run the board of `plan`, valid until
                plan_ends_at
subscriptions  (subscription_id PK, user_id FK, plan, amount_paise, college_code, status, provider_id
                UNIQUE, link_url, link_expires_at, created_at)   built; one row per autopay
                permission, status created|active|ended
payment_plans  (plan, amount_paise, provider_plan_id, created_at)   built; PK (plan, amount_paise);
                monthly prices Razorpay already knows (no client data)
```

The founder's current plan is their latest `paid` row in `plan_orders` with `tokens = 0` whose
`plan_ends_at` has not passed (4 days longer while autopay is active), else Free. Times there are plain UTC. On Starter and Growth `allowance_usage.period_start`
is the exact moment of purchase, so a second plan bought the same day has its own allowance.

Still to design: calls and team seats. Daily fair-use counts live in Redis
(keys `fair:<kind>:<user_id>:<date>`, kept 2 days), and so do daily upload counts
(`uploads:<user_id>:<date>`, India date, kept 2 days).

`size` (Solo founder / Micro / Small / Medium) and `employees` come from the New Business form; see
[SCREENS.md](SCREENS.md).

## Sessions DB (one for now; more with the same schema later)

```
messages        (message_id PK, chat_id, business_id, seq, role, content, created_at)   built;
                role founder|board; unique (chat_id, seq)
verdicts        (verdict_id PK, chat_id, business_id, message_id, verdict, body_json, created_at)
                built; the answer text is the board message; summary (up to 600 characters,
                the rolling window) added with memory; kb_chunk_ids (comma-separated IDs of
                the KB passages the answer cites, up to 10), feedback (helpful|wrong, check
                constraint) and feedback_at added 2026-12-23 (Helpful/Wrong buttons)
                "Make a branch" (2026-12-24) adds no table: it writes copies of a session's
                messages and verdicts (new IDs, same created_at, no feedback) under a new chat,
                in the sessions DB new chats use; agent_outputs are not copied
agent_outputs   (output_id PK, verdict_id FK, business_id, agent, model, output_json,
                input_tokens, output_tokens, created_at)   built
chat_summaries  (chat_id PK, business_id, summary, embedding VECTOR, updated_at)
```

## Database engine and vectors

- **Engine: Oracle, not Postgres.** Oracle AI Database 26ai (formerly 23ai): Oracle Database Free on the VMs for Alpha and the sessions DB; Oracle
  Always Free Autonomous Database for KB and Maintenance. Postgres + pgvector (Supabase) was the earlier plan and
  was dropped because Supabase's free tier pauses when idle and Oracle Always Free gives far more storage at ₹0.
- **No separate vector DB.** Vectors live in `VECTOR` columns (Oracle AI Vector Search) next to the rows they
  describe, so a vector search and a `business_id` filter run in one SQL query.
- **Where vectors are:**
  - `kb`: knowledge chunks, schemes, and private client-document chunks, in one `kb_chunks` table
    (text CLOB, tag columns for industry, plan, agent role and place, `VECTOR(1024, FLOAT32)`, Oracle Text index;
    Disha pages also carry `content_key`, their content file, so a new version replaces the old one; `embed_model` names the
    model that made each vector, and search never mixes two models). Owned by the `kb/` service; schema in
    the KB's migrations (`kb/migrations/`). No vector index until about 50,000
    chunks (exact search is fine below that); then an IVF (neighbor partitions) index.
  - Sessions DB: `chat_summaries.embedding`, for retrieving past sessions of the same business.
- **Embedding model:** `bge-m3`, 1,024 dimensions, run locally on the VM (no API cost), stored as
  `VECTOR(1024, FLOAT32)`. Use the same model for chat summaries so only one model is loaded.
- **KB retrieval** (from the RAG pipeline): embed the question → vector search + Oracle Text keyword search →
  drop expired items (`valid_until`) → reciprocal rank fusion (k = 60) → profile boost (sector, location)
  → rerank top 20 with `bge-reranker-v2-m3` → keep 3 with score ≥ 0.1 (set from the offline eval). If
  nothing passes, the KB tries its trusted-site web fallback; if that finds nothing too, it answers
  `found = false`, without calling an LLM.
- **KB figures:** `kb_benchmarks` rows carry an industry (one of the 14, or `all` for country-wide figures such as
  inflation), a unit, year, country or GLOBAL, and an expiry; they come from the dataset loaders after review.
- **KB visibility:** a row with no `business_id` is shared Disha content; a row with a `business_id` is one
  founder's private upload (collection `uploads`, `batch_id` = the backend's document ID, live at once, personal
  details already removed) and is returned only to that business. Enforced inside the query and again by the
  database (VPD on `kb_chunks` and `kb_feedback`, keyed by the connection's client identifier, migration 0002).
  `hidden_at` is set at once when a founder deletes a business or account (removed for good after 30 days,
  ANSWERS 121); hidden rows are never retrieved.
- **KB feedback:** `kb_feedback` holds one Helpful or Wrong per business per KB passage (note with personal
  details removed; VPD as above). `kb_feedback_totals` holds only two counts per shared Disha passage (no
  business ID, no note), which the maintenance pages read through `GET /feedback/summary` (migration 0003).

## Rules

- **One user, many businesses.** Each chat belongs to exactly one `business_id`. What a founder may use
  comes from their **plan** (per user, not per business); see [BOARD.md](BOARD.md).
- **IDs are created in Alpha** and copied into sessions-DB rows. No cross-DB foreign keys, so the API checks
  IDs exist.
- **Every client row carries `business_id`**, every query filters on it, and Oracle Virtual Private Database
  policies enforce it.
- **One schema for every sessions DB.** Migrations are written once and applied to each sessions DB.

## Routing a request to its sessions DB

1. The request carries `chat_id`.
2. The API looks up the chat in Alpha (owner, business, `messages_db`). Today `messages_db` is always
   `sessions`.
3. It takes a connection from that DB's pool (3-5 connections per pool).
4. All reads and writes for that chat go to that DB. If more sessions DBs are added later, new businesses
   are spread across them; existing chats never move.

## Sizes

| DB | Per item | Capacity |
|---|---|---|
| Sessions DB | ~65 KB per board session (messages 10, verdict 6, agent outputs ~45, summary + vector ~4) | 12 GB ≈ 180,000 sessions; ~780,000 if agent outputs older than 90 days go to Object Storage |
| Alpha | ~15 KB per business | 8 GB ≈ 500,000 businesses |
| KB | ~6.5 KB per chunk (2 KB text, 4 KB 1,024-dim vector, 0.5 KB metadata) | 16 GB ≈ 2.4 M chunks |

## Data protection

DPDP deletion: deleting a user must remove their rows from Alpha, every sessions DB, KB (document chunks),
Maintenance, Object Storage and the copies/dumps lifecycle. Keep a single deletion job that knows every location.
For the KB it calls `POST /privacy/hide`, `/privacy/restore` and `/privacy/delete` (kb/CLAUDE.md); the job, not the
KB, owns the 30-day timer (hidden at once, Disha can restore within 30 days, then deleted; ANSWERS 121). KB backups
still hold deleted rows until they roll over (30 days at most, ANSWERS 120).

Built (2026-12-21, `privacy` feature): the founder's request sets `deleted_at` on the business (or the
user and all their businesses) at once. After 30 days the job in `app/features/privacy/` removes:

| DB | Tables, in this order | Key |
|---|---|---|
| each sessions DB the business's chats point to | `agent_outputs`, `verdicts`, `messages` | `business_id` |
| Alpha | `model_usage`, `business_facts`, `documents`, `call_requests`, `chats`, then `businesses` (only if still deleted and past 30 days) | `business_id` |
| Alpha | `plan_orders` and `subscriptions`: rows are kept as payment records; `user_id` and `link_url` are set to NULL, so they no longer point to the person | `user_id` |
| Alpha, account only | `admin_activity`: rows are kept (who did what); `subject_user_id` is set to NULL | `subject_user_id` |
| Alpha, account only | `allowance_usage`, `consent_records`, then the Clerk account, then `users` (same guard) | `user_id` |

Indexes `ix_businesses_deleted` and `ix_users_deleted` (on `deleted_at`) let the job find what is due
without a full scan. Every table that later stores client data must be added to the job's lists in
`privacy/repository.py`.

Built (2026-12-22): the KB follows the same steps. The founder's delete calls `/privacy/hide` for each
business, a restore calls `/privacy/restore` first, and the job calls `/privacy/delete` before removing
our own rows. Before that, the job saves a row in the **Maint DB**:

| Table | Columns | Why |
|---|---|---|
| `deletion_records` (Maint DB) | `subject_id` (business ID or Clerk user ID, primary key), `kind` (`business` or `account`), `removed_at` | Survives a restore of Alpha or the KB from an older backup. After any restore, `purge reapply --apply` marks each recorded business or account that came back as due again and asks the KB to delete the business's files again; the next `run --apply` removes them. No name, text or anything else about the person. |

Object Storage holds no uploads: the original file is not kept (ANSWERS 107). Backups roll over on their own (KB 30 days,
ANSWERS 120); a restore from one is covered by `reapply`.
