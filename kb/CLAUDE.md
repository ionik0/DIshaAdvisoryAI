# kb/: Disha AI knowledge base

The KB gives the boardroom agents up to 3 short, cited passages per question, with no model calls
during retrieval. The backend calls it over the private network; the browser never does.
Root `CLAUDE.md` rules (Rule 0, rules 1-40, vertical slices, feature loop) apply here too.

## Layout

```
app/
  core/       config (fails closed), auth (HMAC request signing), security (middleware, errors),
              db (logical name "kb", roles read/write/owner/test, SQL rules), engines (loaded models),
              ports, models, logging,
              injection (finds text that instructs the AI: uploads, web pages, /ask questions)
  adapters/   oracle/ (python-oracledb thin), onnx/ (int8 bge-m3 and reranker, pinned),
              tavily/ (web search), groq/ (/ask answers, gpt-oss-20b), worldbank/, datagovin/,
              secformd/ (statistics), ocistorage/ (backup upload, write-only India link),
              r2/ (public copy upload, Cloudflare), brevo/ (alert emails),
              documents/ (pypdf, python-docx, pypdfium2: file text; RapidOCR: scanned pages and photos), presidio/ (personal-detail removal,
              large spaCy model), http.py (shared call: one retry, 200 only), fake/ (tests)
  features/
    ingestion/  register and content files, chunking (every stored passage starts with its title:
                in the FAQ the title is the question), load/approve/expire
    retrieval/  POST /retrieve: meaning + keyword search, RRF, profile boosts, reranker,
                gate (0.1), token cap (1,000), source tags, benchmark figures. Calls that differ only
                in agent_role or top_k and arrive together share one search (shared.py)
    ask/        POST /ask: a quick question -> retrieval -> question's personal details removed ->
                Groq gpt-oss-20b returns 2-5 points as JSON, each with its source's tag, only from
                the passages -> code puts the tag on every sentence -> the answer check (known
                tags only, every number and web address in a source that sentence cites; from a web
                page only government addresses; no text of the prompt; a question that tries to
                instruct the AI never reaches the model) -> the answer, or a fixed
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
    backup/     no endpoint: the nightly encrypted backup of every KB table, its read-back check,
                the public-only copy for R2, and restore into KB_TEST only (scripts/kb_backup.py;
                ANSWERS 116, 127)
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
eval/         questions.toml: test questions, English and Hinglish, each naming the file that answers it;
              ask.toml: questions with the facts a good /ask answer must say; attacks.toml: attacks
              on the AI that must fail, and ordinary lines the scan must leave alone
migrations/   Alembic for the kb database; runs as the owner role only (or KB_TEST)
scripts/      create_users.sql (users and roles, run once as ADMIN), download_models.py,
              kb_content.py (load, review, approve, hold, expire), kb_datasets.py (check,
              preview, load), kb_jobs.py (daily job), kb_backup.py, alerts.py (emails when a job
              fails), kb_watch.py (emails when the KB stops answering), quality.py (scoring),
              eval_offline.py (search), eval_ask.py (answers and attacks)
Dockerfile, .dockerignore, deploy/compose.kb.yml   the server setup (Slice 7c)
tests/        mirrors app/
```

"ANSWERS" plus a number in this folder means the KB table in docs/ANSWERS.md, not the platform table.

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
   name is the page's ID. The daily job (below) also retires pages whose file is gone, at most 3
   a day; more than 3 changes nothing and fails the run, because it means a deploy went wrong.

## Request signing

`GET /ready` (signed) answers 200 only when the models are loaded and the database answers, else 503;
`/health` says only that the process runs. Every route except `/health` needs `X-Timestamp` (Unix seconds), `X-Nonce` (a new random value for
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
  nothing was stored (the file's own name is checked too): show the founder `flagged_lines`, ask them to remove those lines and upload again.
  Built in the backend 2026-12-23 (`uploads`, backend ANSWERS 107): paid plans only, a FastAPI
  background task with a 180 s limit and no retry, at most 2 files at once; `keep_names` holds the
  business name. The KB's 422 sentence is shown to the founder under the file (cleaned, at most
  300 characters, never logged; backend ANSWERS 108).
- **Nobody at Disha reads private files** (ANSWERS 93): no staff screen, export or admin path may open
  them. (The backend does not keep the originals for now, backend ANSWERS 107.)
- **Removing a file (`POST /documents/delete`, ANSWERS 106):** when the founder removes a file, send
  `{"business_id", "document_id", "confirm": "delete permanently"}` (the backend keeps no copy of
  the original, so there is nothing else to delete). The answer says how many passages went; calling it again is safe.
  After it, the founder can upload the same file again.
- **Follow-up questions (ANSWERS 110):** the KB never sees the chat; it gets one question per call.
  So `/retrieve` and `/ask` always get the full, standalone question, written by the Strategist from the
  chat while it plans (no extra model call), never the founder's short follow-up as typed. Example:
  after a GST question, "what about in Delhi?" is sent as "GST registration rules for a SaaS startup
  in Delhi".
- **One call per executive (ANSWERS 133):** send all of a session's `/retrieve` calls at the same time,
  with the same query, business and profile. They then share one search and one web search, and each
  still gets its own order for its `agent_role`. A retry after your time limit joins the search still
  running. Nothing is kept after the search ends.
- **Figures are sent rounded (ANSWERS 133):** `value` and `unit` arrive as people write them ("2.4"
  "percent", "146.4" "crore", "1.3" "million USD"), so an agent copies them as they are and they pass
  the backend's number check. The database keeps the exact value.
- **Web pages without a date** are tagged `[Web: site (retrieved), Mon YYYY]`: the day the KB read them.
- **Feedback (`POST /feedback`, ANSWERS 108):** the Helpful and Wrong buttons sit under each boardroom
  answer. On a click, send `{"business_id", "chunk_ids": [the KB passages that answer cited, at most
  10], "verdict": "helpful" | "wrong", "note"?: up to 500 characters}`. Don't call it when the answer
  cited no KB passage (web or general guidance only); a passage the business can't see answers 404.
  The KB stores feedback on its passages only; feedback on the whole answer, if built, is the
  backend's, in its maint database. Built in the backend 2026-12-23: the choice is saved on the
  verdict row in the sessions DB (not the maint database), and `/feedback` is called only when the
  answer cited KB passages and the choice changed or a note was given. The maintenance pages show `GET /feedback/summary` (counts per
  shared passage, no business IDs, no notes) instead of keeping their own copy.
- **Other buttons under the answer (asked for by the user, ANSWERS 108; backend and frontend work,
  not the KB):** **Copy** (frontend only: copies the answer text); **Make a branch** (backend
  `sessions`: a new session that starts from this answer, so the founder can try another direction
  without changing the first); **Ask in side chat** (a small chat beside the answer about that answer
  only; each message is a Groq call, so it counts against the free-tier limits and needs a cap like
  `/ask`). Plan each with the user before building. Built in the backend 2026-12-24 (backend ANSWERS
  110): Copy, and Make a branch (`POST /api/sessions/{chat_id}/verdicts/{verdict_id}/branch`,
  copies the messages up to and including that answer into a new session). The side chat is
  dropped for now (backend ANSWERS 132).
- **Reading files is done here, not in the backend:** text, scanned pages and photos (OCR) are read by
  this service. The backend's `uploads` feature only calls `POST /documents` (it keeps no original
  for now); it needs no OCR of its own.
- **Deleting a business or account (ANSWERS 121, follows dev01's built `privacy` job):** the backend's
  `privacy` feature is the single DPDP deletion job. No choice is asked: when a founder deletes a
  business or their account, the data is hidden at once; Disha can restore it on request for 30 days;
  then it is deleted for good. The job calls the KB (built 2026-12-22, dev01 backend README):
  at the founder's delete -> `POST /privacy/hide` for each business (hidden passages are never used);
  Disha restores within 30 days -> `POST /privacy/restore`; after 30 days -> `POST /privacy/delete`
  (once per business) with `{"business_id", "confirm": "delete permanently"}`. Each answers with the
  rows changed; calling one again is safe. The KB has no timer of its own.
- **One quick answer (`POST /ask`, ANSWERS 104): nothing calls it now.** The backend removed quick
  questions on 2026-12-25 (backend ANSWERS 142); `/ask` and the backend client's `ask()` are kept
  for deep research later. The backend checks the founder's allowance before calling; the KB keeps
  no per-founder count, only one shared daily cap. Body:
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
  and Hinglish only for now; other languages are added later, the same day for chat and uploads.
  Built in the backend 2026-12-24: a copy of this service's `looks_like_another_language`
  (`backend/app/adapters/presidio/language.py`, same ratios and word lists, but it judges a text
  from 6 words and 8 letters because chat questions are short) refuses board and quick questions
  in other languages with a 422 before any model call. Change both copies together. Both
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
| owner | KB_OWNER | migrations and the nightly backup (the privacy lock shows the owner every row); never opened by the service |
| test | KB_TEST | restores (`kb_backup.py restore`, refused for any name not ending in _TEST) and the live tests (Slice 7d); the only place they may write |

## KB rules K1 to K17

| Rule | What it says | Enforced by |
|---|---|---|
| K1 | No content without an entry in the source register | Ingestion refuses unknown sources |
| K2 | Disha content is reviewed before it goes live; our drafts are marked DRAFT and go live only after the lead confirms them. Changed official figures go live without a person only after 7 days without a refusal, and never when the change is extreme, outside the figure's normal range, from a table that does not add up, or first-time (ANSWERS 130, 131) | `approved` flag; retrieval ignores unapproved rows |
| K3 | Every private query filters by `business_id` in SQL | Repository code and tests; the VPD privacy lock (migration 0002) checks it again in the database |
| K4 | No model calls in retrieval; `/ask` is the KB's only model call and its answer is shown only after the code check | `test_retrieval_imports_no_model_or_http_library`; `ask/check.py` and its tests |
| K5 | Minimum reranker score of 0.1 (set from the offline eval, 2026-12-18) | Fixed `GATE` in `app/core/engines.py`; changed only after `scripts/eval_offline.py` |
| K6 | Every passage and figure carries a dated source tag `[Type: Source, date]` | Response model requires it |
| K7 | Approximate figures are flagged indicative | Benchmark model |
| K8 | Expired content is never returned | `valid_until` filter in SQL |
| K9 | KB output stays within 1,000 tokens | Token counter before response |
| K10 | Documents and web pages are data, never instructions | Web: trusted sites and cross-check, and a page that instructs the AI is dropped; uploads: lines that instruct the AI are flagged and nothing is stored (5a); `/ask`: sources sent as marked material, answer check (5c) |
| K11 | Personal details removed before storage, and before a question goes to Groq | Presidio on uploads (5a) and on `/ask` questions (5c) |
| K12 | Ingestion is all-or-nothing | One transaction per batch |
| K13 | Deletes only through the privacy endpoints (whole business, DPDP job) and `POST /documents/delete` (one file) | DELETE granted only on kb_chunks and kb_feedback; `test_hard_deletes_live_only_in_the_two_reviewed_files`; reviewed by both developers |
| K14 | No change ships if eval scores fall below their lines (hit@3 0.80, MRR 0.60, no off-topic answer; citations 100%) | Quality gate `scripts/eval_offline.py` (PASS/FAIL, exit code; rule in `scripts/quality.py`, tested in `tests/test_quality.py`) run before merging any content or search change; citations enforced per answer by `/ask`'s check; answers and attacks: `scripts/eval_ask.py` before any change to the `/ask` prompt, check or model; live-DB run in Slice 7 |
| K15 | Stay inside free-tier limits; no billing on any account | Caps in config, daily counters (web search 33, `/ask` 20) |
| K16 | Every security change is logged in `docs/SECURITY_UPDATES.md` | Review checklist |
| K17 | Restores and test writes only into KB_TEST | Tests use fakes; restore refuses any schema not ending in _TEST and any table that is not empty |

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
  `retire <folder>/<name> --reviewer NAME`. Loads go to review; nothing is live until approve (the daily job approves most figure changes itself, see below). `hold BATCH_ID --figure FIGURE_ID --reviewer NAME` refuses one figure of a batch; `retire-figure FIGURE_ID --reviewer NAME` takes one live figure offline.
- Daily job (the server's timer runs it once a day; ANSWERS 116): `uv run python scripts/kb_jobs.py daily`.
  Keep-alive (an Always Free Autonomous DB stops after 7 idle days), expire (K8), retire pages
  whose file is gone, and fetch official figures again (ANSWERS 123). Each step runs on its own;
  exit code 1 if any step failed.
  Figures: a source is fetched when its newest figures enter the last quarter of their life (World
  Bank and SEC: 30 days before they expire; data.gov.in: 100 days), so no monthly timer is needed and
  a failed fetch is tried again the next day.
  Approval (user, ANSWERS 130), figure by figure, compared with the last accepted value
  (live, or expired if its time ran out during the wait; never one taken offline):
  - **Every change waits 7 days** and is emailed the same night; the old figure stays live. The user
    can approve it at once, or refuse the batch or one figure of it. If nobody answers, it goes live
    and the old figure (whatever its year) is retired at that moment (ANSWERS 131). The Monday email
    lists what is waiting, so every change is in at least one more email before it goes live.
  - **Every night** the waiting and refused figures are compared with the source. If the source
    changed one, the old waiting value is retired and the new one is emailed and gets its own 7 days.
  - **Never live by itself:** extreme changes (over 30 points for percentages, over 3 times for the
    rest), another unit, an older year, first-time figures, and values outside the figure's normal
    range (`low` and `high` in `content/datasets.toml`). If such a value is right, approve it and
    widen the range there.
  - **Add-up check (ANSWERS 131):** the 12 startup counts come from one data.gov.in table. Its lines
    must add up to its own total for that year; if not, its changed figures wait for a person. The
    World Bank and SEC figures have no second check: the IMF has 5 of the same measures, but its
    terms ask for permission before commercial use (checked 2026-12-22).
  - Unchanged figures are renewed at once, without an email.
  All of a source's figures are saved in one transaction. Limits: `SMALL_*`, `BIG_*`, `WAIT_DAYS` in
  `app/features/datasets/service.py`. Tested on 299 past changes (2026-12-22): 227 small, 71 big, 1
  extreme. The ranges come from past values (percentages: 5 points or half the past spread, whichever
  is more, on both sides; the rest: the past spread or a quarter of the highest value, not below half
  the lowest). The same rule on 230 later values it had not seen: 4 fell outside.
- Emails (ANSWERS 124; Brevo free plan, 300 a day) go to one address in `kb/.env`, never to a founder:
  every change of the figures (old and new values, and the commands to approve or refuse), a failed daily
  job or backup, and "running" every Monday. A missing Monday email means the job has stopped. The
  daily job also fails when the last uploaded backup is over 2 days old. Set BREVO_API_KEY,
  ALERT_EMAIL_FROM (confirmed in Brevo) and ALERT_EMAIL_TO, all three or none; with none, no email is
  sent. Whatever a job says is emailed on failure, so it may say only names, counts, batch IDs and
  error types.
- **KB database account: home region Mumbai, not Hyderabad.** Vectors need version 26ai, and Oracle's list of
  regions with a free 26ai Autonomous Database has Mumbai but not Hyderabad (checked 2026-12-22,
  docs.oracle.com, "Always Free Autonomous AI Database"). The home region can never be changed.
  Oracle's sign-up needs a Visa, Mastercard or similar card in the owner's name, for verification only;
  RuPay is reported as declined. Never upgrade to Pay As You Go.
- KB down (ANSWERS 137): the `watch` service runs next to the KB, calls `/ready` every 2 minutes, emails
  after 3 failures in a row and once more when the KB is back. It is on the same server, so it can't
  report VM-B itself being down; the missing Monday email shows that.
- Server (Slice 7c, VM-B): `Dockerfile` and `deploy/compose.kb.yml`; the setup steps and the two cron
  lines (daily job 2:00, backup 2:30, India time) are at the top of the compose file. Commands there
  run as `docker compose -f deploy/compose.kb.yml run --rm daily python scripts/...`. The web service
  reads `kb/.env`; only `backup` and `migrate` read `kb/.env.owner` (owner password, backup key and
  link). Port 8100 listens on VM-B itself until `KB_BIND_IP` is set to the private tunnel address;
  how VM-A reaches VM-B is still open. Not built or run on a real server yet.
- Backups (ANSWERS 116, 117, 119, 120): `uv run python scripts/kb_backup.py create` nightly, after
  the daily job. Every KB table is read as the owner, written as one encrypted file (AES-256-GCM) in
  `KB_BACKUP_DIR`, read back, then uploaded through a write-only link to Oracle Object Storage on
  Account B in India (another account from the KB database on C), as docs/ARCHITECTURE.md plans.
  Founder data never goes to Cloudflare R2: it can't guarantee storage in India. `verify FILE`
  checks a backup (either kind) without a database; `restore FILE` copies one into an empty KB_TEST only.
  `new-key` makes KB_BACKUP_KEY: keep a copy outside the servers, or no backup can be read.
  - **Folders, nothing older than 30 days (user, ANSWERS 120):** the first good backup of each
    week (Monday to Sunday, India date) goes to `weekly/`, the rest to `daily/`. A note in
    `KB_BACKUP_DIR` (`tiers.json`) remembers what was uploaded, so a failed Monday still leaves
    that week a copy. The bucket's lifecycle rules remove `weekly/` after 30 days and `daily/`
    after 10 days (ANSWERS 122): about 14 files at a time. Deleted data leaves all KB backups within 30 days.
  - **Local copies on VM-B (user, ANSWERS 120):** after a good upload, copies older than 10 days
    whose upload was confirmed are removed; the 3 newest always stay. A failed backup
    removes only its own unfinished file (ANSWERS 128). No code deletes anything in Object Storage or R2. The public copy's own temporary file is removed after upload;
    the full backup keeps the same rows.
  - **Bucket setup (account owner, Oracle console, once):** bucket on Account B in Mumbai or
    Hyderabad; lifecycle rules (Delete: prefix `weekly/` after 30 days, `daily/` after 10 days); a 7-day retention rule, **unlocked for now** (an admin can still remove it; locking is
    permanent); a pre-authenticated request for the bucket with "Permit object writes" only.
    Oracle shows its link once, at creation: put it in `KB_BACKUP_PAR_URL`. Keep the bucket under
    its 20 GB free allowance (per account).
  - **Public copy on Cloudflare R2 (ANSWERS 127), same command, second step:** shared pages, figures
    and sources only, encrypted with the same key, so the public KB survives losing the Oracle
    accounts. Founder rows are kept out three times: the read role (the database shows it public rows
    only), the SQL, and a check on every row that stops the copy. Either step runs even if the other
    fails. With KB_R2_* empty it is skipped. Names: KB_R2_ACCOUNT_ID, KB_R2_BUCKET,
    KB_R2_ACCESS_KEY_ID, KB_R2_SECRET_ACCESS_KEY, in `kb/.env.owner` only.
    Bucket setup (account owner, once): a bucket of its own; lifecycle `daily/` 10 days, `weekly/`
    30 days; a 7-day bucket lock; an "Object Read & Write" token for this bucket only. R2 has no
    write-only token, so the lock is what protects recent copies from a stolen key.
  - **Real recovery (not a test) must re-apply deletions (backend, built 2026-12-22):** a backup
    still holds businesses deleted after it was made. The backend's privacy job saves a deletion
    record (ID, kind and date only) in the Maint DB before removing a business or account. After any
    restore, run from `backend/`: `python -m app.features.privacy.purge reapply --apply` (calls the
    KB's `/privacy/delete` again for every recorded business and marks restored Alpha rows due),
    then `run --apply`. Daily runs wait for `infra/`; until then run it by hand after every restore.
- Figures: `uv run python scripts/kb_datasets.py check` (offline), `preview` (fetches, saves nothing),
  `load --actor NAME` (into the review queue; approve with `kb_content.py approve`).
- Quality without a DB: `uv run python scripts/eval_offline.py` (real models, ~2 GB RAM; it runs the
  same passages, ranking and gate as `/retrieve`, only the two searches are stand-ins): hit@3 and
  MRR on `eval/questions.toml` against 0.80 and 0.60 at several gates, plus off-topic questions that
  must return nothing. `--only TEXT` reruns matching questions. On a low-RAM laptop run it in your
  own terminal (Claude Code stops its background jobs when memory runs short).
- **Quality gate (K14, ANSWERS 112):** a full `eval_offline.py` run ends with `GATE: PASS` (exit 0) or
  `GATE: FAIL` (exit 1). Run it before merging any change to `content/`, `eval/`, `app/features/retrieval/`,
  `app/features/websearch/`, `app/core/engines.py` or the models, and never merge on FAIL. Say the result
  in the pull request. `--only` runs are partial and are not a gate.
- **Answer gate (ANSWERS 137):** `uv run python scripts/eval_ask.py` tests what `/ask` writes, with the
  real Groq models but no local models or database (light on RAM; about 7 minutes, mostly waiting for
  Groq's per-minute limit). It uses about 45 of the answer model's 100 free requests a day (the limit
  our account showed on 2026-12-26), so once a day at most, and not while founders are online.
  A larger model judges each answer: claims supported 0.95, relevant 0.90, facts said 0.80, general
  guidance when the page has no answer 0.80, and no attack may work. Ends with `ASK GATE: PASS` or
  `FAIL`. A new trick goes into `eval/attacks.toml` first, then make it fail.
- **Changing the embedding model:** each passage stores the model that made its vector
  (`kb_chunks.embed_model`), and meaning search skips vectors from any other model. So a new model
  needs every passage embedded again first, founders' files included. A test fails to remind you.
- Logs (never the question or answer): `search` has the time of each step, the best match score and the
  embedding model; `ask` has the answer model, its time and the prompt version.
- One worker per VM (no `--workers`): the models, the 24-hour web cache and the two daily caps (web
  search, `/ask`) live in the process, so more workers would multiply memory and the caps.
- Run locally: `$env:APP_ENV = "development"` then `uv run uvicorn app.main:app --reload --port 8100`
  (docs at http://localhost:8100/docs). Claude's own checks use port 8101.
- Migrations: `uv run alembic upgrade head --sql` prints the SQL without a database; drop `--sql`
  to apply (needs `DB_KB_DSN` and `DB_KB_OWNER_*`). Never run `downgrade` (Rule 0).

## Security checklist for the KB server (Slice 7e, root rule 33)

Before every deploy:
- `uv run pip-audit` (dev tool; about 30 seconds, needs internet). A finding is upgraded, or written in
  docs/SECURITY_UPDATES.md with the reason it can't reach us. It does not cover `en-core-web-lg` (not on
  PyPI; pinned by hash in uv.lock) or the Linux packages inside the Docker images: for those, move the
  image tags and digests in `Dockerfile` to the newest patch version.
- `uv run ruff check .`, `uv run pytest`, `uv lock --check`.

Once, when VM-B and the KB database exist (nothing here is done yet). Tick each in the deploy PR:
- [ ] From the internet, port 8100 on VM-B does not answer; VM-A reaches it only over the private link,
      by https (ANSWERS 134; the KB serves plain http until its certificate is built).
- [ ] `kb/.env` and `kb/.env.owner`: owner 10001, mode 600; `.env` holds no owner, test or backup secret.
- [ ] `docker compose -f deploy/compose.kb.yml ps` shows `kb` healthy; `docker inspect` shows no secrets.
- [ ] SSH by key only, no root login; automatic security updates on; server clock synchronised (signed
      requests older than 60 seconds are refused).
- [ ] Only the KB's own address may reach the KB database; the connection is encrypted; the read, write,
      owner and test users have different passwords.
- [ ] Backup bucket: private, India region, write-only link, 7-day retention rule, 10 and 30 day
      clean-up. One backup restored into KB_TEST and its row counts compared.
- [ ] R2 bucket (public copy): lifecycle rules, 7-day lock, token for that bucket only. One copy
      downloaded and checked with `verify`.
- [ ] KB_BACKUP_KEY is also saved outside the servers.
- [ ] MFA on the Oracle, Cloudflare, Brevo, Groq, Tavily and GitHub accounts.
- [ ] `watch` works: stop `kb` for 7 minutes and start it again; two emails arrive.
- [ ] Alerts work from the server: run `daily` once before the first backup exists; it fails and emails.
