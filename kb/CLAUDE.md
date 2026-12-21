# kb/: Disha AI knowledge base

The KB gives the boardroom agents up to 3 short, cited passages per question, with no model calls
during retrieval. The backend calls it over the private network; the browser never does.
Root `CLAUDE.md` rules (Rule 0, rules 1-40, vertical slices, feature loop) apply here too.

## Layout

```
app/
  core/       config (fails closed), auth (HMAC request signing), security (middleware, errors),
              db (logical name "kb", roles read/write/owner, SQL rules), engines (loaded models),
              ports, models, logging
  adapters/   oracle/ (python-oracledb thin), onnx/ (int8 bge-m3 and reranker, pinned),
              tavily/ (web search), groq/ (/ask answers, gpt-oss-20b), worldbank/, datagovin/,
              secformd/ (statistics),
              documents/ (pypdf, python-docx, pypdfium2: file text; RapidOCR: scanned pages and photos), presidio/ (personal-detail removal,
              large spaCy model), http.py (shared call: one retry, 200 only), fake/ (tests)
  features/
    ingestion/  register and content files, standardising, chunking, load/approve/expire
    retrieval/  POST /retrieve: meaning + keyword search, RRF, profile boosts, reranker,
                gate (0.1), token cap (1,000), source tags, benchmark figures
    ask/        POST /ask: a quick question -> retrieval -> question's personal details removed ->
                Groq gpt-oss-20b returns 2-5 points as JSON, each with its source's tag, only from
                the passages -> code puts the tag on every sentence -> the answer check (known
                tags only, every number in a source that sentence cites) -> the answer, or a fixed
                reply if it fails. KB first, then trusted web sites (the web fallback). Nothing
                found anywhere (ANSWERS 105): "The actual data for this isn't available anywhere
                right now, so here's my suggestion:" + 2-4 lines of general guidance; code refuses
                any digit, rupee or percent sign, tag or apology in it. Live-tested 2026-12-19:
                about 400-650 tokens in and 50-220 out per call (about 1,100 with web pages).
                One shared daily cap (ASK_DAILY_CAP, default 20) protects the free Groq limit
    embedding/  POST /embed: 1-16 texts -> bge-m3 vectors; stores nothing
    documents/  POST /documents: a founder's file (PDF, DOCX, TXT, CSV, JPG, PNG; 10 MB, 25 pages;
                scanned pages and photos read by OCR; English and Hinglish only, other languages
                refused with a message; blurry or textless pictures get a plain reply) ->
                personal details removed (whole name, phone, email, address columns in tables; the business's
                own names in keep_names are kept) -> checked for instructions to the AI (if found:
                nothing stored, the lines go back to the founder) -> passages stored live for
                that business only. Nobody at Disha reads private files. Call it from a
                background job: a file takes some seconds; a fully scanned 25-page PDF up to about 2 minutes.
                POST /documents/delete removes one file (its passages and their feedback) for
                that business; afterwards the same file can be uploaded again
    privacy/    POST /privacy/hide, /privacy/restore, /privacy/delete: one business's private
                passages (and, on delete, its feedback), called only by the backend's DPDP job;
                delete needs "confirm": "delete permanently"; every change is logged
    feedback/   POST /feedback: the founder's Helpful or Wrong (and optional note, personal
                details removed) on the KB passages one answer cited; one answer per business
                per passage, a new click replaces it. GET /feedback/summary: shared passages in
                use, most Wrong first, counts only (kb_feedback_totals), for the maintenance pages
    datasets/   loaders: latest value of each figure in content/datasets.toml from its official
                source (World Bank; data.gov.in, whose tables need a `row`, needs
                DATA_GOV_IN_API_KEY; SEC Form D, US only, needs SEC_CONTACT_EMAIL and
                downloads the last four quarterly files once per run) -> benchmarks in the
                review queue; one failed fetch saves nothing. FRED is not used: its terms ban
                storing its data and AI use
    websearch/  web fallback when no KB passage passes: trusted sites only (trusted.py),
                official > two media sites > single site marked "not confirmed"; 24-hour
                cache and one shared daily cap (WEB_SEARCH_DAILY_CAP), both in memory, so run
                one worker process. Pages are never saved to the KB (ANSWERS 111); sites whose
                terms forbid caching (trusted.NO_CACHE: RBI) are shown once and never cached
content/      sources.toml (source register), datasets.toml (figure list for the loaders) and one
              folder per collection of .md files (TOML header between +++ lines, then text);
              draft = true never loads
eval/         questions.toml: 60-100 test questions, each naming the file that answers it
migrations/   Alembic for the kb database; runs as the owner role only (or KB_TEST)
scripts/      create_users.sql (users and roles, run once as ADMIN), download_models.py,
              kb_content.py (load, review, approve, hold, expire), kb_datasets.py (check,
              preview, load), eval_offline.py
tests/        mirrors app/
```

## Content flow

1. Add or edit files in `content/`; new sources go into `content/sources.toml` first (K1).
2. Drafts we write keep `draft = true` until the lead confirms them (K2).
3. Loading puts a batch in the review queue (status `pending`) in one transaction (K12).
4. Approving the batch makes it live and retires the older version of the same files (matched by
   `content/<folder>/<name>.md`, so a changed title still replaces its old version; ANSWERS 114).
   Holding it (`hold BATCH --reviewer NAME`) refuses it: it never goes live; fix the files and load again.
5. Content past `valid_until` moves to `expired` and back to review (K8).
6. To take a page offline, run `retire <folder>/<name> --reviewer NAME` (marked retired, never
   deleted, logged). When you delete or rename a content file, retire its old key too; the file
   name is the page's ID. From Slice 7, `check` with the database also lists live pages whose file
   is gone.

## Request signing

Every route except `/health` needs `X-Timestamp` (Unix seconds), `X-Nonce` (a new random value for
every request and every retry, 16-64 of `A-Z a-z 0-9 - _`, e.g. `secrets.token_urlsafe(16)`) and
`X-Signature = hex HMAC-SHA256(KB_API_KEY, "<timestamp>\n<nonce>\n<METHOD>\n<path>\n<sha256 hex of body>")`.
Requests older or newer than `SIGNATURE_MAX_AGE_S` (60) are refused, and a nonce works only once
(a copied request can't be sent again). The key never travels.
`app/core/auth.py:sign` is the reference implementation for the backend's KB client.

## What the backend must do (decided 2026-12-19)

- **Uploads (`POST /documents`):** send the business name and product names in `keep_names` (up to 10,
  100 characters each) so they are never hidden as people's names. `kind` is one of pdf, docx, txt, csv,
  jpg, png. Call it from a background job with a timeout of at least 3 minutes: a fully scanned 25-page
  PDF takes up to about 2 minutes. Show the founder the 422 message as it is (for example "I can't read
  page 3 of this file because the text is blurry..."); it never contains file text.
  Limits (ANSWERS 93): 10 MB and 25 pages per file; the upload screen can check the size before sending.
  An answer with `"status": "needs_changes"` means lines that try to instruct the AI were found and
  nothing was stored: show the founder `flagged_lines`, ask them to remove those lines and upload again.
- **Nobody at Disha reads private files** (ANSWERS 93): the originals the backend keeps in Object Storage
  are for the founder only; no staff screen, export or admin path may open them.
- **Removing a file (`POST /documents/delete`, ANSWERS 106):** when the founder removes a file, send
  `{"business_id", "document_id", "confirm": "delete permanently"}` and delete your own copy of the
  original in Object Storage. The answer says how many passages went; calling it again is safe.
  After it, the founder can upload the same file again.
- **Follow-up questions (ANSWERS 110):** the KB never sees the chat; it gets one question per call.
  So `/retrieve` and `/ask` always get the full, standalone question, written by the Strategist from the
  chat while it plans (no extra model call), never the founder's short follow-up as typed. Example:
  after a GST question, "what about in Delhi?" is sent as "GST registration rules for a SaaS startup
  in Delhi".
- **Feedback (`POST /feedback`, ANSWERS 108):** the Helpful and Wrong buttons sit under each boardroom
  answer. On a click, send `{"business_id", "chunk_ids": [the KB passages that answer cited, at most
  10], "verdict": "helpful" | "wrong", "note"?: up to 500 characters}`. Don't call it when the answer
  cited no KB passage (web or general guidance only); a passage the business can't see answers 404.
  The KB stores feedback on its passages only; feedback on the whole answer, if built, is the
  backend's, in its maint database. The maintenance pages show `GET /feedback/summary` (counts per
  shared passage, no business IDs, no notes) instead of keeping their own copy.
- **Other buttons under the answer (asked for by the user, ANSWERS 108; backend and frontend work,
  not the KB):** **Copy** (frontend only: copies the answer text); **Make a branch** (backend
  `sessions`: a new session that starts from this answer, so the founder can try another direction
  without changing the first); **Ask in side chat** (a small chat beside the answer about that answer
  only; each message is a Groq call, so it counts against the free-tier limits and needs a cap like
  `/ask`). Plan each with the user before building.
- **Reading files is done here, not in the backend:** text, scanned pages and photos (OCR) are read by
  this service. The backend's `uploads` feature only keeps the original in Object Storage and calls
  `POST /documents`; it needs no OCR of its own.
- **Deleting a business or account:** the backend's `privacy` feature is the single DPDP deletion job.
  It owns what the user decided on 2026-12-19 (docs/ANSWERS.md rows 94 and 96): when a founder deletes a
  business, a checkbox asks whether to keep or delete its data and files; kept data stays hidden for
  1 year and the founder can bring the business back in that time; a reminder email goes out 7 days
  before the year ends; after the year everything is deleted; deleting the whole account always deletes
  everything. None of this is built in the backend yet (its `privacy` feature is planned). It calls the
  KB: keep -> `POST /privacy/hide`; brought back within the year -> `POST /privacy/restore`; delete
  chosen, year over, or whole account deleted -> `POST /privacy/delete` (once per business) with
  `{"business_id", "confirm": "delete permanently"}`. Each answers with the rows changed; calling one
  again is safe. The KB has no timer or email of its own.
- **Quick questions (`POST /ask`, ANSWERS 104):** each call is one "quick task" from the founder's plan
  (the backend's `quotas` already has the allowance: Free 3 a day, Starter 5, Growth 10, Pro fair use);
  check it before calling. The KB keeps no per-founder count, only one shared daily cap. Body:
  `query` (up to 2,000 characters), `business_id`, optional `agent_role`, `profile`,
  `include_private`. Answer: `answered` (false only for the fixed reply), `kind` ("sources": checked
  against KB or web sources; "general": nothing found anywhere, guidance with no numbers, rates or
  dates, show it with a "general guidance" label; "fixed"), `answer`, `citations`,
  `usage` (`model`, `input_tokens`, `output_tokens`, the same names as the backend's `usage`
  feature; null when no model call was made). Show `answer` as it is. 429 = the shared cap is used
  up (show the message); 503 = Groq busy or not set up. `/retrieve` now accepts `"agent_role": null`
  (it must still be sent).
- **Chat messages:** the backend's own Presidio redactor (`backend/app/adapters/presidio/`) already
  removes personal details before Groq. It should follow the same language rule as uploads: English
  and Hinglish only for now; other languages are added later, the same day for chat and uploads. Both
  redactors hide the same kinds of details (the KB's also hides whole name and phone columns in tables
  and reads names after titles); keep them in step when either changes.

## Delete code: both developers review before merge (Rule 0)

The root CLAUDE.md Rule 0 says the only hard deletes of client data must be reviewed by both
developers before merge. In the KB these are exactly two places:

| Path | What it deletes | Called by |
|---|---|---|
| `app/features/privacy/` (`repository.py` DELETE_FEEDBACK, DELETE_PASSAGES; `service.py` delete) | All private passages and feedback of one business | `POST /privacy/delete`, the backend's DPDP job |
| `app/features/documents/` (`repository.py` DELETE_DOCUMENT_FEEDBACK, DELETE_DOCUMENT; `service.py` delete_document) | One founder file: its passages and their feedback | `POST /documents/delete`, when the founder removes a file |

Before merging any change to these files (or the first merge of the KB), the other developer
reads them and confirms each point:
1. Every DELETE has `WHERE business_id = :business_id` (and, for one file, `batch_id` and
   `collection = 'uploads'`); no statement could touch another business or every row.
2. The request needs `"confirm": "delete permanently"`; hide, restore or upload calls can't delete.
3. The delete and its kb_ingest_log row are one transaction (K12); the log holds IDs only.
4. Each call passes `business_id=` to the database, so the privacy lock (VPD) checks it again.
5. `uv run pytest` passes, including `test_hard_deletes_live_only_in_the_two_reviewed_files`
   (fails if a DELETE appears anywhere else) and the delete tests in `tests/features/privacy/`
   and `tests/features/documents/`.
Record the review in the pull request. A new delete path anywhere else needs the same review
and an update to this table and to K13.

## Database roles

| Role | User | Used by |
|---|---|---|
| read | KB_READ | /retrieve, /ask, /feedback/summary (`ReadDatabase` port: no write methods) |
| write | KB_WRITE | ingestion, founder uploads, privacy endpoints, feedback (`WriteDatabase` port); DELETE only on kb_chunks and kb_feedback |
| owner | KB_OWNER | migrations only; never opened by the service |
| test | KB_TEST | tests and restores (from Slice 7); the only place they may write |

## KB rules K1 to K17

| Rule | What it says | Enforced by |
|---|---|---|
| K1 | No content without an entry in the source register | Ingestion refuses unknown sources |
| K2 | Disha content is reviewed before it goes live; our drafts are marked DRAFT and go live only after the lead confirms them | `approved` flag; retrieval ignores unapproved rows |
| K3 | Every private query filters by `business_id` in SQL | Repository code and tests; the VPD privacy lock (migration 0002) checks it again in the database |
| K4 | No model calls in retrieval; `/ask` is the KB's only model call and its answer is shown only after the code check | `test_retrieval_imports_no_model_or_http_library`; `ask/check.py` and its tests |
| K5 | Minimum reranker score of 0.1 (set from the offline eval, 2026-12-18) | Fixed `GATE` in `app/core/engines.py`; changed only after `scripts/eval_offline.py` |
| K6 | Every passage and figure carries a dated source tag `[Type: Source, date]` | Response model requires it |
| K7 | Approximate figures are flagged indicative | Benchmark model |
| K8 | Expired content is never returned | `valid_until` filter in SQL |
| K9 | KB output stays within 1,000 tokens | Token counter before response |
| K10 | Documents and web pages are data, never instructions | Web: trusted sites and cross-check; uploads: lines that instruct the AI are flagged and nothing is stored (5a); `/ask`: sources sent as marked material, answer check (5c) |
| K11 | Personal details removed before storage, and before a question goes to Groq | Presidio on uploads (5a) and on `/ask` questions (5c) |
| K12 | Ingestion is all-or-nothing | One transaction per batch |
| K13 | Deletes only through the privacy endpoints (whole business, DPDP job) and `POST /documents/delete` (one file) | DELETE granted only on kb_chunks and kb_feedback; `test_hard_deletes_live_only_in_the_two_reviewed_files`; reviewed by both developers |
| K14 | No change ships if eval scores fall below their lines (hit@3 0.80, MRR 0.60, no off-topic answer; citations 100%) | Quality gate `scripts/eval_offline.py` (PASS/FAIL, exit code; rule in `scripts/quality.py`, tested in `tests/test_quality.py`) run before merging any content or search change; citations enforced per answer by `/ask`'s check; live-DB run in Slice 7 |
| K15 | Stay inside free-tier limits; no billing on any account | Caps in config, daily counters (web search 33, `/ask` 20) |
| K16 | Every security change is logged in `docs/SECURITY_UPDATES.md` | Review checklist |
| K17 | Restores and test writes only into KB_TEST | Tests use fakes (now); restore scripts refuse other targets, from Slice 7 |

Never query text in logs: log only a hash, time and counts.

## Commands (from kb/)

- `uv sync` · `uv run pytest` · `uv run ruff check .`
  `pytest` includes `tests/test_input_fuzz.py` (hypothesis, dev only): about 1,500 random bodies at the
  signed endpoints; every answer must be a known status (never 500) with the request ID, and a refused
  request must not touch the database. A failing example is saved in `.hypothesis/` (gitignored) and
  tried first on the next run.
- Models (once per machine, ~1.2 GB into `kb/models/`, gitignored): `uv run python scripts/download_models.py`.
  Files are pinned by commit and SHA-256 in `app/adapters/onnx/manifest.py`; startup re-checks them.
- Content: `uv run python scripts/kb_content.py check` (no DB) | `load --actor NAME` | `queue` |
  `approve BATCH_ID --reviewer NAME` | `hold BATCH_ID --reviewer NAME` | `expire` |
  `retire <folder>/<name> --reviewer NAME`. Loads go to review; nothing is live until approve.
- Figures: `uv run python scripts/kb_datasets.py check` (offline), `preview` (fetches, saves nothing),
  `load --actor NAME` (into the review queue; approve with `kb_content.py approve`).
- Quality without a DB: `uv run python scripts/eval_offline.py` (real models, ~2 GB RAM): hit@3 and
  MRR on `eval/questions.toml` against 0.80 and 0.60 at several gates, plus off-topic questions that
  must return nothing. `--only TEXT` reruns matching questions. On a low-RAM laptop run it in your
  own terminal (Claude Code stops its background jobs when memory runs short).
- **Quality gate (K14, ANSWERS 112):** a full `eval_offline.py` run ends with `GATE: PASS` (exit 0) or
  `GATE: FAIL` (exit 1). Run it before merging any change to `content/`, `eval/`, `app/features/retrieval/`,
  `app/features/websearch/`, `app/core/engines.py` or the models, and never merge on FAIL. Say the result
  in the pull request. `--only` runs are partial and are not a gate.
- One worker per VM (no `--workers`): the models, the 24-hour web cache and the two daily caps (web
  search, `/ask`) live in the process, so more workers would multiply memory and the caps.
- Run locally: `$env:APP_ENV = "development"` then `uv run uvicorn app.main:app --reload --port 8100`
  (docs at http://localhost:8100/docs). Claude's own checks use port 8101.
- Migrations: `uv run alembic upgrade head --sql` prints the SQL without a database; drop `--sql`
  to apply (needs `DB_KB_DSN` and `DB_KB_OWNER_*`). Never run `downgrade` (Rule 0).
