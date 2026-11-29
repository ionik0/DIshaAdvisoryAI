# Decisions

Short log of deliberate choices. Newest first. Format: date, decision, why, consequence.

## Open questions

Ask the user before acting on any of these.

1. **Prototype repo** (`protoype2`): reuse parts of it in `frontend/`, or start fresh?
2. **Auth:** the prototype uses Clerk; the system design says FastAPI JWT + Google sign-in (Authlib).
3. **Visual style:** the prototype brief says black background; the current screens are light.
4. **Backend code structure:** should `backend/` follow the same vertical-slice + ports/adapters layout as `kb/`?
   (Suggested: yes.)
5. **Verdict size limit:** the system design says 6 KB; another note says "6008 Kb". Confirm with Disha.
6. **"LD"** in the old backup list: assumed to mean the Alpha DB copy. Confirm.
7. **Maintenance DB** structure is not decided.
8. **Pay As You Go:** the system design suggests it later; the RAG repo rule says never. Current rule: not
   until Disha approves a paid step.
9. **Groq tokens-per-minute** per model vs 4–7+ calls of up to 8K tokens per session. Verify before building
   the orchestrator.
10. **Model memory on VM-A:** bge-m3 and bge-reranker-v2-m3 at query time, next to Oracle DB Free, Redis and
    FastAPI on a 2 OCPU / 12 GB ARM VM. Measure latency and RAM before committing.
11. Who writes the real KB content, and in which languages.

## 2026-11-29: RAG pipeline moved into this repo as `kb/`; KB DB on Account C
- **Decision:** `farhangit12/RAG-KB-system` branch `rag-pipeline` imported under `kb/` with full history
  (git subtree), with the owner's agreement. KB DB is Account C's Autonomous DB #1. The KB service runs on VM-B
  and the main backend calls it over HTTP with `X-API-Key`. The `dev0` branch is not imported (paid stack).
- **Why:** One repo for all code and context. C keeps A from holding two primaries (Alpha and KB).
- **Consequence:** `kb/` keeps its own `CLAUDE.md` and `docs/decisions.md` (its decision 016 records this).
  Its JSONL backups go to B2 and C's block volume.

## 2026-11-29: Oracle for all databases, vectors in Oracle AI Vector Search
- **Decision:** No Postgres and no separate vector DB. Vectors are `VECTOR(1024, FLOAT32)` columns (bge-m3).
- **Why:** Oracle Always Free gives the most storage at ₹0, the RAG pipeline is already built on it, and keeping
  vectors next to the rows lets one query filter by `business_id` and search vectors together.

## 2026-11-29: Strict no-delete rule
- **Decision:** CLAUDE.md "Rule 0": Claude never deletes or damages data without fresh, explicit, specific
  confirmation, even when asked. Test data never lives in real databases. Destructive commands are denied or
  gated in `.claude/settings.json`.
- **Why:** Data is the most important asset; a mistaken cleanup of test data must never touch company data.

## 2026-11-29: 3 OCI accounts, not 4; consolidate to 1 later
- **Decision:** Run on 3 Oracle Cloud accounts: A (app + Alpha), B (stage DBs + workers),
  C (Alpha copy, stage copies, KB on Autonomous DB #1, Maintenance on Autonomous DB #2).
  Move to fewer accounts, ending at 1, as monthly revenue grows.
- **Why:** The team has 3 accounts available, not 4. We only need the VMs, so roles can be moved between accounts.
- **Consequence:** Code addresses databases only by logical name with one DSN env var each; infra is split into
  per-role compose files. GlitchTip (planned on account D) is replaced by Sentry free. Before consolidating to one
  account, B2 restores must be proven, since same-account copies give no protection against losing the account.

## 2026-11-29: Stage is chosen per business, not per user
- **Decision:** Stage is picked on the New Business form and stored on the business.
- **Why:** The screens show this; the earlier design doc said "at sign-up", which conflicts with one user owning
  many businesses at different stages.

## 2026-11-29: One monorepo
- **Decision:** `frontend/` (Next.js, TypeScript, pnpm), `backend/` (FastAPI, uv), `infra/` in one repo.
- **Why:** Small team, shared docs and stage config, one PR can change API and UI together.
