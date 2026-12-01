# Data model

Identity and routing live in **Alpha**. Advisory data lives in one of four **stage DBs** (same schema).
Knowledge lives in **KB**. Ops data lives in **Maintenance** (structure to be finalised).
Where each DB physically runs: [ARCHITECTURE.md](ARCHITECTURE.md#logical-databases).

## Alpha DB

```
users          (user_id PK = Clerk user ID, created_at, deleted_at)   built; name, email, phone stay in Clerk
consent_records (record_id PK, user_id FK, version, anonymised_use, created_at)   built; rows only added
businesses     (business_id PK, user_id FK, name, industry, business_size, team_size, stage,
                stage_db, capital_inr, users_count, paying_users, created_at, updated_at,
                deleted_at)   built; team_size includes founders; profile_json comes later
chats          (chat_id PK, business_id FK, user_id FK, stage_db, title, created_at, last_active_at,
                deleted_at)   built
stage_history  (business_id FK, from_stage, to_stage, changed_at)
quotas         (user_id FK, day, sessions_used)
pending_facts  (fact_id PK, business_id FK, field, value, source, confirmed)
decisions      (decision_id PK, business_id FK, chat_id, text, follow_up_on, outcome)
```

`size` (Solo founder / Micro / Small / Medium) and `employees` come from the New Business form; see
[SCREENS.md](SCREENS.md). Auth sessions are also stored in Alpha (table TBD with the auth work).

## Stage DBs (DB1–DB4, identical schema)

```
messages        (message_id PK, chat_id, business_id, seq, role, content, created_at)   built;
                role founder|board; unique (chat_id, seq)
verdicts        (verdict_id PK, chat_id, business_id, seq, verdict_6kb, summary_150t, created_at)
agent_outputs   (output_id PK, verdict_id FK, agent, claims_json, created_at)
chat_summaries  (chat_id PK, business_id, summary, embedding VECTOR, updated_at)
```

## Database engine and vectors

- **Engine: Oracle, not Postgres.** Oracle AI Database 26ai (formerly 23ai): Oracle Database Free on the VMs for Alpha and the stage DBs; Oracle
  Always Free Autonomous Database for KB and Maintenance. Postgres + pgvector (Supabase) was the earlier plan and
  was dropped because Supabase's free tier pauses when idle and Oracle Always Free gives far more storage at ₹0.
- **No separate vector DB.** Vectors live in `VECTOR` columns (Oracle AI Vector Search) next to the rows they
  describe, so a vector search and a `business_id` filter run in one SQL query.
- **Where vectors are:**
  - `kb`: knowledge chunks, schemes, and private client-document chunks, in one `kb_chunks` table
    (text CLOB, JSON metadata, `VECTOR(1024, FLOAT32)`, Oracle Text index). Owned by the `kb/` service; schema in
    [kb/sql/oracle/001_kb_chunks.sql](../kb/sql/oracle/001_kb_chunks.sql). No vector index until about 50,000
    chunks (exact search is fine below that); then an IVF (neighbor partitions) index.
  - Stage DBs: `chat_summaries.embedding`, for retrieving past sessions of the same business.
- **Embedding model:** `bge-m3`, 1,024 dimensions, run locally on the VM (no API cost), stored as
  `VECTOR(1024, FLOAT32)`. Use the same model for chat summaries so only one model is loaded.
- **KB retrieval** (from the RAG pipeline): embed the question → vector search + Oracle Text keyword search →
  drop expired items (`valid_until`) → reciprocal rank fusion (k = 60) → profile boost (sector, stage, location)
  → rerank top 20 with `bge-reranker-v2-m3` → keep 3 with score ≥ 0.2. If nothing passes, return a fixed
  "not in the knowledge base" reply without calling the LLM.
- **KB visibility:** `public`, `internal` (never indexed), `private` (one founder's upload; needs `business_id`).
  Enforced inside the query.

## Rules

- **One user, many businesses.** Stage is chosen **per business** at creation, not per user at sign-up.
  Each chat belongs to exactly one `business_id`.
- **IDs are created in Alpha** and copied into stage rows. No cross-DB foreign keys, so the API checks IDs exist.
- **Every client row carries `business_id`**, every query filters on it, and Oracle Virtual Private Database
  policies enforce it.
- **One schema, four DBs.** Migrations are written once and applied to `stage1`–`stage4`.

## Routing a request to its stage DB

1. The request carries `chat_id`.
2. The API looks up `chat_id → business_id → stage_db` in Alpha and caches it in Redis for 1 hour.
3. It takes a connection from that stage's pool (3–5 connections per pool).
4. All reads and writes for that chat go to that stage DB.

**When a business changes stage:** update `businesses.stage` and `stage_db`, add a `stage_history` row, and
send new chats to the new stage DB. Old chats stay where they are. For memory, the context builder reads chat
summaries from the current and the previous stage DB.

## Sizes

| DB | Per item | Capacity |
|---|---|---|
| Stage DB | ~65 KB per board session (messages 10, verdict 6, agent outputs ~45, summary + vector ~4) | DB1 (2 GB) ≈ 30,000 sessions; ~130,000 if agent outputs older than 90 days go to Object Storage |
| Alpha | ~15 KB per business | 8 GB ≈ 500,000 businesses |
| KB | ~6.5 KB per chunk (2 KB text, 4 KB 1,024-dim vector, 0.5 KB metadata) | 16 GB ≈ 2.4 M chunks |

## Data protection

DPDP deletion: deleting a user must remove their rows from Alpha, every stage DB, KB (document chunks),
Maintenance, Object Storage and the copies/dumps lifecycle. Keep a single deletion job that knows every location.
