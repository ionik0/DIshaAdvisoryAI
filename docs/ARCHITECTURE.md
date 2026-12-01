# Architecture

Vercel serves the Next.js frontend. Everything else runs on Oracle Cloud (OCI) Always Free accounts in
Mumbai or Hyderabad, plus free tiers of external services. Target cost for the prototype and free pilot: ₹0/month
(domain only, about ₹1,000/year).

## Accounts (current: 3)

The original design used 4 OCI accounts. We have **3**, and the plan is to consolidate to **1** as monthly
revenue grows and paid capacity becomes affordable. The number of accounts is an infra detail; code must not
depend on it (see "Logical databases" below).

| Account | Role | Runs |
|---|---|---|
| **A: App** (VM-A) | Serves every API request, holds identity | Caddy, FastAPI, orchestrator, Redis, Presidio, **Alpha DB** (Oracle DB Free), Object Storage (uploads) |
| **B: Stage data** (VM-B) | Advisory data | **DB1–DB4** as 4 pluggable DBs in one Oracle DB Free instance, Celery workers (memory extraction, OCR, ingestion, scheme refresh, embeddings), **KB service** (`kb/`, with the bge-m3 and reranker models) |
| **C: Backup, KB, maintenance** (VM-C) | Copies + supporting data | Oracle DB Free with **Alpha copy** and **DB1–DB4 copies**; Always Free Autonomous DB #1 = **KB DB** (vectors); Always Free Autonomous DB #2 = **Maintenance DB** |

Each account belongs to a different teammate, in their own name, with their own card (Oracle allows one Free
Tier account per person). Owners add the team admin as an IAM user; nobody shares passwords. Owners log in at
least monthly so accounts aren't treated as idle.

Errors go to **Sentry free** (the old plan self-hosted GlitchTip on account D, which no longer exists).

## Request path

```
Browser ─pages─> Vercel (Next.js)
Browser ─API──> Cloudflare (DNS, TLS, rate limit) ─> VM-A Caddy ─/api/*─> FastAPI
FastAPI ─> Alpha DB (A) · stage DBs (B) · Redis (A) · Groq / Tavily / Firecrawl
FastAPI ─HTTP + X-API-Key─> KB service on VM-B ─> KB DB (C)
FastAPI ─SSE─> browser
FastAPI ─Celery job via Redis─> workers on VM-B ─> stage DB, Maintenance DB
```

Only Cloudflare can reach VM-A. The API accepts browser calls only from the Vercel domain (CORS). Databases
accept connections only from our VMs' IPs, over TLS.

Full step-by-step request flow (auth, quota, voice, guardrails, context, board, verdict, stream, after-job)
is in [BOARD.md](BOARD.md#request-flow).

## Logical databases

Code uses logical names only. Physical placement lives in env/config.

| Logical name | Env var | Primary today | Copy today | Contents |
|---|---|---|---|---|
| `alpha` | `DB_ALPHA_DSN` | A, DB Free | C, every 6 h | users, businesses, chat index, stage routing, quotas, facts, decisions |
| `stage1` | `DB_STAGE1_DSN` | B, PDB | C, nightly | Ideation businesses' messages, verdicts, agent outputs, summaries |
| `stage2` | `DB_STAGE2_DSN` | B, PDB | C, nightly | same, MVP |
| `stage3` | `DB_STAGE3_DSN` | B, PDB | C, nightly | same, Early Traction |
| `stage4` | `DB_STAGE4_DSN` | B, PDB | C, nightly | same, Scaling |
| `kb` | `DB_KB_DSN` | C, Autonomous DB #1 | dump to B2 nightly | knowledge chunks, schemes, client document chunks (all with vectors) |
| `maint` | `DB_MAINT_DSN` | C, Autonomous DB #2 | dump to B2 nightly | usage, costs, eval results, feedback, job logs |

Each `DB_<NAME>_DSN` has matching `DB_<NAME>_USER` and `DB_<NAME>_PASSWORD` vars (backend
`app/core/db.py`). The backend has no `kb` settings: it reaches the KB through the `kb/` service.
Backup jobs use separate `*_COPY_DSN` vars for the copy targets.

**Rule:** the API never assumes two logical DBs are on the same server, and never derives a host from a
logical name. Moving a database = changing an env var and running the restore, nothing else.

## Storage budgets

Oracle Database Free: 2 CPUs, 2 GB RAM, 12 GB user data per instance. Always Free Autonomous DB: 20 GB each,
2 per account, stopped after 7 days idle (a daily health-check query keeps the KB awake).

| Instance | Budget |
|---|---|
| A: Alpha DB | up to 8 GB |
| B: DB1 / DB2 / DB3 / DB4 | 2 / 2 / 3 / 5 GB |
| C: Alpha copy + stage copies | must fit 12 GB together; rebalance from real usage |
| C: KB (Autonomous) | up to 16 GB |
| C: Maintenance (Autonomous) | up to 16 GB |

Real write rate at the free LLM ceiling (~20 sessions/day × ~65 KB) is about 1.3 MB/day, under 1 GB/year, so
C's shared 12 GB is not a practical limit for a long time. Alerts fire at 80% of each budget.

## Backups

| What | Copy goes to | How often | Method |
|---|---|---|---|
| Alpha DB | C (Alpha copy) | every 6 h | Data Pump export → import |
| DB1–DB4 | C (stage copies) | nightly | Data Pump export per PDB → import |
| KB DB | B2 (and C block volume) | nightly | `python -m app.cli backup` in `kb/` (JSONL with vectors); source files are kept so the KB can be re-ingested |
| Maintenance DB | B2 | nightly | Data Pump export |
| All dumps, compressed | Backblaze B2 | nightly, latest kept | upload |
| Restore test | C | monthly | restore a dump into a test schema |

Dumps are staged on each VM's block volume, keeping the last 7.

Every primary has a copy in a **different account** from itself. Losing A or B: restore from C. Losing C:
primaries are intact; re-create copies, restore KB/Maintenance from B2.

## Migration path: 3 accounts → 1

Done as monthly revenue grows and Disha approves paid capacity. Until Disha approves a paid step, the rule is:
no billing upgrades (no Oracle Pay As You Go, no billing details on Groq).

1. Each role is its own compose file in `infra/` (`app`, `stage`, `backup`). Consolidating means running
   several roles on one VM and pointing env vars at the new locations.
2. A single Oracle DB Free instance caps at 12 GB, so on one account the stage DBs and Alpha will not all fit
   one DB Free; expect to move the larger ones to paid Autonomous DB at that point.
3. **Copies in the same account don't protect against losing that account.** Before consolidating, B2 dumps
   must be verified by restore tests, because they become the only off-account copy.
4. Order: move C's roles first (copies are rebuildable), then B, then A (identity) last.

## Upgrade order as usage grows

Groq (or a paid model for the Strategist only) → Tavily → Langfuse. Oracle can stay free longest.

## Risks

| Risk | Mitigation |
|---|---|
| An account is suspended | One owner per account, cross-account copies, B2 dumps, infra scripted (Compose + Terraform) so it can be rebuilt in hours |
| A1 capacity unavailable | Try both regions, retry; Pay As You Go gets priority |
| A1 allowance halved | Design for 2 OCPU / 12 GB per VM; anything more is headroom |
| No built-in DB backups (DB Free) | Data Pump jobs, monthly restore test |
| Weaker reasoning from open models | Strict schemas, tools for numbers, verification gate; paid Strategist first |
| Groq rate limits | Queue sessions, show estimated wait, spread agents across models |
| Client data on a teammate's account | Data stays in India, IAM limited to admin, DPDP deletion job covers every DB and Object Storage |
| C holds all copies + KB + maintenance | Primaries remain on A and B; KB and maintenance also dumped to B2 |
