# Decisions

Short log of deliberate choices. Newest first. Format: date, decision, why, consequence.

## 2026-12-31 — Evaluation checks and admin monitoring

Run the fast offline checks in Actions. Keep live models, retrieval and deployment separate
so a push cannot consume founder quota. The admin API serves a small validated local
summary and seven India-calendar days of aggregate Redis counters. Software results,
saved-answer checks and operational data remain separate. Redis writes are best effort,
so outages can leave gaps. Measurements start after stream admission and include early
disconnects. Only model calls returning a reply contribute tokens and call counts.
Feedback totals count successful submissions, including revised choices.

## Open questions

Ask the user before acting on any of these.

1. **Prototype repo** (`protoype2`): reuse parts of it in `frontend/`, or start fresh?
2. **Clerk data location:** Clerk stores user accounts (name, email) outside India. Confirm this is
   acceptable under rule 10 and the DPDP Act, and say so in the consent screen. Business data stays in Oracle.
3. ~~Visual style~~ Answered 2026-12-22: Swiss style (uistyleguide.com "Minimalism & Swiss Style") with
   a light/dark toggle, built on shadcn/ui (see below).
4. **Verdict size limit:** the system design says 6 KB; another note says "6008 Kb". Confirm with Disha.
5. **"LD"** in the old backup list: assumed to mean the Alpha DB copy. Confirm.
6. **Maintenance DB** structure is not decided beyond its first table, `deletion_records`
   (2026-12-22, privacy). The Maint DB is itself backed up nightly: restoring it would lose records
   newer than its backup, so never restore the Maint DB together with Alpha without checking.
7. **Pay As You Go:** the system design suggests it later; the RAG repo rule says never. Current rule: not
   until Disha approves a paid step.
8. ~~Groq tokens-per-minute~~ Answered 2026-12-03: 8,000 tokens a minute and 200,000 a day per model
   on the free tier (see "Boardroom" below).
9. **Model memory on VM-B:** the KB service loads bge-m3 and bge-reranker-v2-m3 next to Oracle DB Free (4 PDBs)
   and Celery workers on a 2 OCPU / 12 GB ARM VM. Measure latency and RAM before committing.
10. Who writes the real KB content, and in which languages.
11. **Plan details not yet confirmed by Disha** (`Disha_plan2.pdf` is a design, "Case A"): every price
    and count, fair-use limits, the session definition, and what Free keeps from "Included in every
    paid plan" (memory, uploads, voice and so on). The PDF says prices include all payment fees.
    The CFO's model on Growth is still to be chosen.
12. ~~Payments: provider~~ Answered 2026-12-21: Razorpay for plans (its signed webhook tells the backend
    about a payment), Topmate for consultant calls. Everything is on sale, Pro monthly with autopay.
13. **Paid models:** which paid model APIs (premium, standard) are approved, and from when. Each needs the
    user's yes (CLAUDE.md rule 3).
14. **Team seats:** how 3 or 5 people share one Pro account and its businesses (today one owner per business).
15. **Deep research and quick tasks:** what each one does.
16. **Arguers and Deep mode** from the old stage design: keep in some form, or drop?
17. **How VM-A reaches the KB on VM-B:** the backend requires `KB_URL` to be `https://` in
    production (rule 29). **Answered 2026-12-22: https** (KB ANSWERS 134), so this check
    stays. Still to build: the KB's certificate and the backend trusting it.
18. **Old deletion records:** `deletion_records` grows by one row per removed business or account.
    Rows could be removed once no backup can still hold that business (the longest backup
    retention). Not decided; nothing is removed for now.
19. ~~Number check versus simple sums~~ Answered 2026-12-23: code-checked sums (see below).

## 2026-12-25: Pro carry-over and standard models; quick tasks removed
- **Decision:** quick tasks and Quick questions are removed (ANSWERS 142). Pro's unused board
  sessions carry over one month only (ANSWERS 144), and after the month's sessions Pro goes on with
  the same board on Claude Haiku 4.5 (ANSWERS 143).
- **How:** the carried number is saved on the month's `allowance_usage` row (`carried_in`) at its
  first session, so a month never needs more than the month before it and the limit check stays
  one MERGE. Pro monthly's month before must have been renewed with no gap over the 4-day autopay
  grace. A used-up Pro session gets a "standard" reservation (counted by fair use, not taken from
  the plan); the boardroom swaps the models and checks the daily spending limit again for them.
- **Consequence:** the old `quick_task` value stays allowed in the table's check so old rows keep
  passing (no destructive migration). The DECISIONS entry of 2026-12-23 on quick questions no longer
  applies.

## 2026-12-25: Board mascots: our own pixel-art animals, in full colour
- **Decision:** each board member has a small pixel-art mascot (ANSWERS 141): Strategist owl, CMO
  peacock, CFO squirrel with a coin, Funding Finder fox, CEO tiger with a crown, COO elephant in a
  hard hat, CCO otter with a shell. They stand as a party next to the session title, only the
  members the plan seats, and act out the progress (working ones hop, finished ones get a tick,
  failed or unpicked ones go grey).
- **Not GitHub's mascots:** the user asked for those first. GitHub's brand page says mascots must
  not be used as app or product branding and public use needs GitHub's approval, so we drew our own.
- **Full colour** is the one exception to "one signal red" (the user chose it over monochrome).
- **No image files:** each sprite is a 16 x 16 letter grid in `frontend/src/features/boardroom/sprites.ts`,
  turned into inline SVG rectangles once at load. It ships in the page's JavaScript (a few KB), so
  there is nothing to download, prefetch or cache and no extra request.

## 2026-12-25: Session view stays still while the board answers
- On Ask, the question is shown at once after the earlier messages and scrolled to the top of the
  screen once (smooth, or instant with reduce motion); the progress and then the verdict grow under
  it with no further scrolling, as in other chat apps. The conversation keeps a minimum height so the
  page does not shrink or jump when the saved messages reload and take the live copy's place.

## 2026-12-25: Founder website design: Swiss minimalist, one signal red
- **Decision:** the real founder website keeps the current Swiss style (ANSWERS 137): black, white,
  cream bands, Helvetica, square corners, no shadows, a 2px black rule opening each section. Added:
  one signal red (`--signal`, `#D52B1E` light, `#FF6B5E` dark) used only for "Not viable", errors and
  the "working now" dot (`--destructive` now uses it too, so there is one red); a 4/8 column split
  (`.split`) for label and content; fixed-width digits (`.num`) for numbers.
- The verdict shows filled squares out of three (3 Viable, 2 Viable with conditions, 1 Not viable),
  so it reads without relying on colour.
- Helvetica stays for now (Android phones show Arial or Roboto); Inter through `next/font` is the
  option if the look must match on every phone.
- Session and verdict were built first; the user then asked for every other screen at once
  (2026-12-25, ANSWERS 138): sidebar session list, Home, sign-in and sign-up pages, Businesses, the
  business page, All sessions, Plans. Privacy and terms pages wait for Disha's text.
- Sign-in uses our own `/sign-in` and `/sign-up` pages with Clerk's form, set in code
  (`proxy.ts`, `AuthProvider.tsx`), so no environment variable is needed.
- The sidebar learns which business is on screen from a small shared context
  (`shared/lib/currentBusiness.tsx`): the business and session pages mark their business ID, which
  they already loaded from the backend. It changes only what the menu lists; the backend still
  checks ownership on every call.
- All sessions asks for each business's sessions at the same time, because the backend has no
  "all my sessions" endpoint; founders have only a few businesses. Add the endpoint if that grows.
- **Why:** the style already works and passes contrast checks; a single accent keeps it minimal and
  makes a Not viable verdict impossible to miss.

## 2026-12-25: Paid plans run on Amazon Bedrock, India-only routing
- **Decision:** paid plans' models run on Amazon Bedrock (ANSWERS 136), only through India
  geographic inference profiles (`in.` model IDs, Mumbai and Hyderabad). The Bedrock adapter refuses
  any other model ID or region, so founders' questions never leave India through it.
- Starter and Growth use Claude Sonnet 5 for every agent; Pro uses Opus 5 for the Strategist and
  Sonnet 5 for the executives. Only India IDs that AWS itself shows are used; Haiku 4.5 and GPT-5.6
  can be added once their India IDs and prices are confirmed.
- Billing is automatic: founders pay Disha through Razorpay into Disha's bank account; AWS bills that
  account monthly by UPI AutoPay (at most ₹15,000 per debit). Limits: the app's daily spend limit,
  each founder's quota, and an AWS budget action that blocks Bedrock when the month's budget is
  reached. This replaces "prepaid credit, auto-recharge off" in BOARD.md.
- No new package: the adapter uses httpx and an Amazon Bedrock API key as a bearer token. AWS calls
  long-term Bedrock API keys "for exploration"; our servers are on Oracle, not AWS, so some
  long-lived secret is needed either way. The key is limited to Bedrock on the India profiles, has
  an expiry date and is renewed.
- Prices are the list price plus 10% until AWS's exact India prices are copied in.
- **Why:** UPI AutoPay for monthly bills (no international card), models inside India (rule 10), a
  built-in hard spending cap, and AWS Activate credits can pay for Claude on Bedrock.

## 2026-12-25: Admin Deletions page lists deleted accounts and businesses (second rule 9 exception)
- **Decision:** the admin Deletions page lists every account and every business founders deleted
  that is waiting out its 30 days, across all founders, soonest removed first, with Restore
  (ANSWERS 131). This is a second admin-only exception to rule 9, limited like the first: admin
  API only, behind the admin list, 20 rows a page, reading only IDs, business names and
  `deleted_at`.
- Restore uses privacy's own `restore_business` and `restore_account`, the same code as the
  `purge.py restore-*` commands, so there is one restore path: the KB first, then Alpha, and in
  production never without the KB. A business of a deleted account is listed only with its
  account and comes back only with it. Rows past 30 days have no Restore; the next run removes them.
- A refused restore answers 200 with `restored: false` and the reason, because the admin needs the
  reason, and nothing changed. Only restores that worked go in the activity log.
- The restore functions now return a `RestoreResult` (restored, message, the founder's ID) instead
  of text, so the admin API can log the founder. If the 30 days end during an account restore,
  the result is "Too late" (it used to say "Restored, with 0 businesses."). These are changes to
  privacy code, so they need both developers' review before merge (Rule 0).
- **Why:** founders ask Disha to undo a deletion by email or phone; Disha needs to see what can
  still come back without the command line.

## 2026-12-24: Admin Calls queue reads call requests across businesses (rule 9 exception)
- **Decision:** the admin Calls queue lists included-call requests from all businesses: open ones
  oldest first, closed ones most recently closed first (ANSWERS 129). This is an approved exception
  to rule 9 (ANSWERS 130), limited to the admin API, behind the admin list, 20 rows a page, reading
  only `call_requests` and business names by ID. Closing a request still updates one row by
  `request_id` and `business_id`, only from `requested`.
- Mark done keeps the call used; Cancel gives it back to the plan period it came from, as the
  founder's own cancel does. The admin API has no Redis, so calls are given back through
  `quotas.give_back`, which touches only the database (calls have no fair-use counter).
- Founder names come from Clerk for the page's founders in one call; if Clerk is not set up or
  fails, the queue still shows (without names), because handling requests matters more.
- **Why:** Disha does not know who asked until it looks, so a per-founder view would not work.
  Keeping the exception inside the separate admin app keeps the founders' API fully per-business.
  Later the admin API gets its own database login, so this read cannot happen anywhere else.
- **Free-tier limits used:** one Clerk call and two small queries per page; one index.

## 2026-12-24: Admin Check with Razorpay reuses the webhook's code; autopay setups shown
- **Decision:** "Check with Razorpay" (ANSWERS 124, 127) is the founder's own "Check again" run by an
  admin for one of that founder's orders or autopay setups: it asks Razorpay and records a payment
  only through the same `_confirm` / `_confirm_month` the webhook uses, which check the amount, the
  currency and the payment page, and are safe to run many times. Both now return what happened, so
  the admin sees "now paid", "already paid", "not paid", "does not match" or "ended".
- The founder page also lists Pro monthly autopay setups, because a first month that Razorpay took
  while our webhook was missed leaves no row in the payments list, only a setup still "created".
- The activity log's allowed actions were widened once for slices 2 to 4 (ANSWERS 128), so the
  constraint is changed only once.
- **Why:** one confirmation path means an admin can never record a payment the webhook would have
  refused, and never start a plan without money Razorpay confirms (rule 25).
- **Free-tier limits used:** one Razorpay API call per check (reading a payment page or a
  subscription; Razorpay charges a fee only on payments).

## 2026-12-24: Admin dashboard: a separate API app and site, admins by Clerk ID, read-only first
- **Decision:** the admin endpoints run as their own FastAPI app (`backend/app/admin_main.py`, port
  8010 locally) from the same code, and the admin website is its own Next.js project in `admin/`
  with the same package versions as `frontend/` (ANSWERS 122). Admins sign in through the same
  Clerk app as founders (ANSWERS 121) and are listed by Clerk user ID in `ADMIN_USER_IDS`
  (ANSWERS 120). Anyone else gets 404, as for another founder's object.
- **Daily active** = founders whose `users.last_seen_on` is today (India time), written when the
  founders' app loads consent, at most once a day thanks to a Redis key (ANSWERS 123). Clerk's own
  "last active" was not used: counting it would need Clerk calls over every founder.
- **Founder names and emails stay in Clerk.** The list and search ask Clerk (`GET /users`, ANSWERS
  125) and join our data by user ID in one query of at most 20 IDs. Nothing personal is copied
  into our database for the dashboard.
- **Slice 1 is read only** (overview, founders list with search, founder page, activity log). Payment
  fixes come next and only as "Check with Razorpay" (ANSWERS 124): no starting a plan by hand.
  Then call requests, then deletions with Restore (ANSWERS 126).
- **Why:** a separate app means a bug in the founders' API can never expose admin routes, and the
  admin API can later get its own limited database login. Same Clerk app: no second sign-in system
  to run (zero budget). Read only first: the riskiest actions (payments, deletions) come one at a
  time, each with its own review.
- **Free-tier limits used:** Clerk Backend API calls on the free plan (one per founders page or
  search, one per founder page; its rate limit is met with capped retries), one Redis key per
  founder per day, a second Vercel project on the free plan.

## 2026-12-24: Consultant calls: requested in the app, extra calls on Topmate
- **Decision:** a founder requests an included call in the app (a business and an optional note);
  one call is taken from the plan (quotas, kind `call`) and saved in `call_requests`. Cancelling an
  open request gives the call back. Disha is not emailed and no phone or email is stored; Disha
  sees requests in the admin dashboard (not built yet) and reads the founder's sign-in email from
  Clerk. Extra calls are booked and paid on Topmate and are not counted (ANSWERS 113-115). Calls
  are counted in `allowance_usage`, whose check constraint was dropped and added again with
  `call` (ANSWERS 116).
- **Why:** Topmate has no API or webhook, so the app can't see bookings there. Counting calls with
  the other allowances reuses tested code (period, refill, give back) and shows them on My usage.
  Not storing contact details keeps less personal data and nothing leaves India.
- **Consequence:** until the admin dashboard is built, nobody at Disha is told about a request;
  only a founder can close one (cancel). Marking a request done comes with the admin dashboard.
  Pro yearly's quarterly 60-minute review and priority booking stay catalogue text. The phone,
  email and Topmate link are settings (`CONSULTANT_PHONE`, `CONSULTANT_EMAIL`,
  `CONSULTANT_TOPMATE_URL`), empty until Disha gives them (QUESTIONS_FOR_LATER row 14).

## 2026-12-25: Side chat dropped for now; voice built last
- **Decision:** the side chat (a small chat about one answer, not added to the session) is dropped
  for now: not built and not planned (ANSWERS 132). Copy and Make a branch stay. Voice (Groq
  Whisper) is built last, after every other feature.
- **Why:** the user's choice, to spend the build time on paid models and the features founders pay
  for first.

## 2026-12-24: Chat language rule, Copy and Make a branch; side chat on hold
- **Decision:** a board question or quick question that looks like another language than English
  or Hinglish is refused with a 422 before any model call (ANSWERS 110), using a copy of the KB's
  check. Devanagari Hindi is refused too, the same as the KB. Chat judges a text from 6 words and 8
  letters; the KB waits for 30 words. "Make a branch" starts a new session holding copies of the
  messages up to and including the chosen answer, and copies of their answers without feedback.
  The side chat is on hold (ANSWERS 111).
- **Why:** the board and the KB should accept the same languages, and refusing early costs no
  session and no Groq capacity. With the KB's 30-word minimum almost no chat question would be
  judged. Copying (not pointing at the old messages) keeps each session in one sessions DB (rule
  15) and lets the founder go a different way without changing the original.
- **Consequence:** the language check lives in two places (`kb/` and `backend/app/adapters/presidio/language.py`);
  a change to the rule must be made in both. A branch counts toward the business's session limit.
  Its copies are not tied to the original, so deleting one session never touches the other; the
  DPDP job removes both by `business_id`. Agent outputs (`agent_outputs`) are not copied.

## 2026-12-23: Uploads: paid plans, no original kept, read in a background task

- **Decision:** a founder on a paid plan uploads a file (PDF, DOCX, TXT, CSV, JPG, PNG; at most
  10 MB) as base64 JSON to `POST /api/businesses/{business_id}/documents`. The reply comes at once
  (202, `reading`); a FastAPI background task sends the file to the KB's `/documents` (180 s, no
  retry, at most 2 at a time) and saves the result in the Alpha table `documents`. The original file
  is not kept. 20 files per business, 10 uploads a day per founder (ANSWERS 107). Removing a file
  deletes its KB passages first, then its row; a file still being read can't be removed.
- **Why:** the four choices were the user's (ANSWERS 107). Base64 JSON needs no new package
  (multipart would need `python-multipart`). Not keeping the file means no Object Storage, nothing
  more for the DPDP job and no paid storage. A background task keeps the request short (the KB
  may take 2 minutes) without Celery, which is not set up yet. The KB first, then the row, so a
  failed KB delete leaves the file listed and the founder can try again; nothing can be left in
  the KB without a row pointing at it. Remove is a POST, like the privacy and autopay actions, so
  CORS stays GET and POST.
- **Consequence:** a file being read when the backend restarts is lost; after 10 minutes it shows as
  failed and the founder uploads it again (its day count is not given back in that case). When the
  KB can't read a file, its own sentence for the founder is shown (cleaned, at most 300 characters,
  in `documents.message`; the user asked for it, ANSWERS 108). The file
  can't be downloaded or shown again. When Celery exists, the reading can move to a worker without
  changing the API. Next.js passes on only 10 MB of a body by default, so `next.config.ts` raises
  `proxyClientMaxBodySize` to 15 MB; the production limit on Vercel must be checked before launch.

## 2026-12-23: Quick questions: a quick task each, given back when no checked answer came

- **Decision:** a quick question is `POST /api/businesses/{business_id}/quick-questions`, answered
  by the KB's `/ask`. It uses one quick task (ANSWERS 104 of the KB table), given back when the KB
  is not set up, down, busy, at its shared daily cap, or sends its fixed reply. General guidance
  keeps the quick task. Answers are not saved, no `model_usage` row is written, the call is never
  retried and gets 30 s.
- **Why:** the founder should pay only for a checked answer, like the board session that is given
  back when no verdict is saved. Not saving answers keeps the first version small (no table, no
  migration, nothing more for the DPDP job to delete); the model call is the KB's, on the free
  Groq model, already capped by the KB per day. A retry would use the KB's cap and a model call
  twice; the KB may search web sites, so `/retrieve`'s 8 s is too short.
- **Consequence:** a quick answer is gone when the page is left. Saving them (a history list) and
  recording their tokens can be added later with a migration if wanted.

## 2026-12-23: The number check accepts one step of arithmetic, worked out in code

- **Decision:** a verdict number passes if the code finds it one step away from the allowed
  numbers (founder, business details, calculator results, history): the sum, difference, product
  or ratio of two of them, a ratio as a percentage, or one of them times or divided by a time
  factor (4, 7, 12, 30, 52, 365). Ratios may be rounded to a whole number (nearest, down, up) or
  to one or two decimals. Time factors are never combined with each other. At most the first 100
  numbers are combined; the history is listed last. Two steps or more are still refused.
- **Why:** the user chose this (ANSWERS 104). With a real model the verdict kept writing simple
  sums (rent + other costs, a month's break-even per day), which failed about 3 of 4 sessions on
  questions with numbers. Every number the founder sees is still worked out by code (rule 19);
  the model only picks which sum to show. A wrong sum is still caught (seen on 2026-12-23:
  "Rs 24,000 (3334 x 8)" was refused; the right answer is 26,672).
- **Consequence:** in tests with real Groq, 3 of 4 such sessions passed instead of 1 of 4. A
  made-up number can now pass if it happens to equal a one-step sum of the founder's numbers;
  the judge model (paid plans) is the later safeguard. The verdict prompt tells the model it may
  do one simple step and no more.

## 2026-12-23: Helpful/Wrong feedback is saved on the verdict row and sent to the KB

- **Decision:** the founder's choice (`helpful` or `wrong`) and its time are two columns on
  `verdicts` in the sessions DB, next to the IDs of the KB passages the answer cites
  (`kb_chunk_ids`, at most 10, only those whose tag appears in the answer). The KB's `/feedback`
  gets those IDs, the choice and the optional note (personal details removed). The note itself is
  not stored by the backend.
- **Why:** the choice belongs to one answer of one business, so it lives with the answer and is
  deleted with it (DPDP job). The KB keeps its own counts per passage (kb/CLAUDE.md), so the backend
  needs no feedback table and no copy in the Maint DB.
- **Consequence:** one additive migration on the sessions DB. Pressing again changes the choice; the
  KB is called again only if the choice changed or a note was given. A KB failure never loses the
  choice (it is saved first).

## 2026-12-23: Low reasoning for every board call; an agent's over-long lists are cut

- **Decision:** the plan, the agents and the verdict ask Groq for `reasoning_effort: "low"`. A Groq
  `json_validate_failed` refusal counts as a bad answer (agent left out, plan fails, verdict gets
  its retry), not a crash. An agent's list longer than its limit keeps its first items, and a
  missing confidence counts as "low"; everything else outside `AgentFinding` is still refused. The
  agents' prompt lists each calculator with its exact input names.
- **Why:** measured on 2026-12-23 with SAMPLE questions. With Groq's default reasoning the hidden
  thinking used most of the 1,500 output tokens: Groq refused 2 of 6 agent answers and every
  verdict of a real session as cut-off JSON. With "low": no refusals, about a third of the tokens.
  The 20b model wrote too many points, or left out confidence, in most answers at every reasoning
  level, and refusing those lost the executive. Without the input names every calculation was
  refused, because the model guessed the names.
- **Consequence:** fewer tokens per session (helps the 8,000 tokens a minute free limit). If answer
  quality drops, the verdict's level can go back up only together with a larger output budget
  (rule 17 would need changing). The number check is unchanged (open question 19).

## 2026-12-22: Privacy reaches the KB; deletion records in the Maint DB; reapply after a restore

- **Decision:** the DPDP job drives the KB with the same three steps as Alpha (kb/CLAUDE.md,
  ANSWERS 121). The founder's delete calls `/privacy/hide` for each business; a KB that doesn't
  answer is only logged, because the business is already hidden in Alpha and the job deletes the
  files later. A restore calls `/privacy/restore` first and changes nothing if the KB fails, so the
  two never disagree. The job saves a deletion record, then calls `/privacy/delete`, then removes
  our own rows; a KB failure leaves that business (and its account) for the next run.
- **Deletion records** (`deletion_records`: subject ID, `business` or `account`, date) live in the
  **Maint DB**, on a different account from Alpha, so restoring Alpha or the KB from a backup can't
  erase them. Accounts are recorded too, not only businesses as kb/CLAUDE.md first said: otherwise
  a restored Alpha would bring back a removed person's user row, consent records and quotas. A
  Clerk user ID is a random ID that points to nothing once Clerk deleted the account.
- **reapply** never deletes rows itself: it marks restored copies due (a date past the 30 days)
  and asks the KB to delete every recorded business again; the reviewed `run --apply` does the
  rest. It runs by hand after any restore for now; daily runs wait for `infra/`.
- **Fail closed:** `run --apply` refuses to start without the Maint DB in every environment, and
  without the KB in production. Restores refuse without the KB in production. Development may run
  without the KB (the local KB needs its own database), with a warning.
- **Why:** kb/CLAUDE.md ("Real recovery must re-apply deletions") and DPDP: a deletion must stay
  done even after a restore.
- **Consequence:** a local `run --apply` now needs `DB_MAINT_*` (the local-DB script creates
  `DISHA_MAINT_TEST`). `reapply --apply` makes one KB call per recorded business, one after the
  other; fine for a hand-run command, to revisit when records number in the thousands.

## 2026-12-22: The board searches the KB once per executive; the board never fails because of the KB

- **Decision:** after planning, the boardroom calls the KB's `/retrieve` once for each executive
  the Strategist picked, at the same time (`agent_role` ranks the passages for that executive). The
  query is a standalone question the Strategist writes in its planning answer (`kb_query`, no extra
  model call; kb/CLAUDE.md, ANSWERS 110); without one, the founder's question is sent. Personal
  details are removed from it first. When the KB is not set up, slow or down, the board goes on
  without it and logs a warning.
- **Number check:** a KB benchmark figure passes only on the same line as its tag, at most 120
  characters away; an indicative one also needs "about" or "indicative". A tag counts with or
  without its date (the KB sends "[Type: Source, Mon YYYY]", docs/BOARD.md writes "[Type: Source]").
  The session's own tags are skipped when looking for numbers, so the year in a tag is not flagged;
  only a date may follow the source name, so no other number can hide in a tag. Numbers in passage
  text do not pass: only benchmark figures do (docs/BOARD.md).
- **Why:** one call per executive gives each the passages for its own job; the KB runs on our own VM
  (no free-tier cost per call). Advice still works when the KB is down.
- **Consequence:** up to 6 parallel `/retrieve` calls per session on Pro (2 on Free). If the KB's
  single worker turns out slow, change this to one call with `agent_role` null.

## 2026-12-22: Frontend look: Swiss style on shadcn/ui, sidebar layout, light and dark mode
- **Decision:** The frontend uses shadcn/ui components (Tailwind CSS v4, Radix) styled in the Swiss style from
  uistyleguide.com: black and white, cream (`#F5F1E8`) bands, tan (`#B38B6D`) only for hover rules, Helvetica,
  square corners, no shadows or gradients, 2px top rules instead of card borders. A shadcn sidebar block replaces
  the top bar. A sun/moon button switches light and dark mode (next-themes; starts on the computer's setting).
- **Why:** The user asked for shadcn blocks and this style (ANSWERS rows 90, 91). It suits a SaaS dashboard.
- **Consequence:** shadcn components live in `frontend/src/shared/ui/` (lower-case files), the sidebar and theme
  in the new `frontend/src/features/shell/`. Grey and tan are never used for text (they fail WCAG AA); secondary
  text is `#4B5563` (light) or `#A3A3A3` (dark). Tailwind is pinned at 4.3.3: 4.3.4 and later need Node 20.19 or
  newer, and this PC runs Node 20.18.1. Moving to Node 22 later lifts that pin. Clerk's sign-in box gets black,
  square corners and Helvetica, but stays light in dark mode (a dark Clerk theme needs the `@clerk/themes` package).
  Page content and behaviour did not change.

## 2026-12-21: Cloudflare R2 replaces Backblaze B2; client data stays on Oracle in India
- **Decision:** The storage outside Oracle is Cloudflare R2 (10 GB free), only for backups without client
  data. Backups with client data stay on our Oracle accounts in India, always in a different account
  from the original.
- **Why:** Backblaze has no storage in India (only the US, Canada and Amsterdam), which breaks rule 10.
  Cloudflare can't guarantee India either, so neither may hold client data. Of the two, Cloudflare is
  already in the design, charges nothing for downloads, and can lock backups against deletion.
- **Consequence:** Until encrypted copies abroad are allowed, client data has no copy outside Oracle.
  R2 needs a "subscription" checkout even for free use; if it asks for a card, ask the user first
  (rule 3). `kb/docs/` still names Backblaze; its owner should update it. Older entries below that
  mention B2 are replaced by this one.

## 2026-12-21: Times are converted in the Oracle adapter, always UTC
- **Decision:** Every connection's time zone is set to UTC, times with a zone are turned into UTC before
  they are sent, and `TIMESTAMP WITH TIME ZONE` values get UTC back when read.
- **Why:** python-oracledb drops the zone both ways. On a PC on India time, times were saved 5:30 hours
  off, and comparing one read back with a UTC time crashed: restoring a deleted account, and the
  deletion job for an account that had businesses.
- **Consequence:** No feature needs its own conversion. Rows saved earlier on a PC on India time still
  read back correctly, but SQL compares them 5:30 hours off; only the local test database has such
  rows. Database servers must run on UTC.

## 2026-12-21: Billing: everything on sale; autopay for Pro monthly, one payment for Pro yearly
- **Decision:** All plans and tokens can be bought. Pro monthly uses Razorpay Subscriptions. Pro yearly
  is one payment for 13 months, not autopay. Each paid month of autopay is saved as its own row in
  `plan_orders`. Turning autopay off cancels it at Razorpay at once; the founder keeps the month
  they paid for. A founder can't buy another plan while autopay is on.
- **Why:** The user wants every plan on sale, with autopay for monthly (docs/ANSWERS.md, row 85).
  Razorpay's docs give ₹15,000 as the most one UPI autopay charge can be, and Pro yearly is ₹29,999.
  One row per month means access, refills and records work the same for every plan.
- **Consequence:** A yearly founder renews by paying again. Razorpay must turn on Subscriptions for
  the account, and its docs call UPI autopay "early access", so check that UPI is offered before
  launch. A late charge leaves the plan running for 4 days. A new monthly price applies to new
  buyers only.

## 2026-12-21: Billing: one-time plans through Razorpay Payment Links
- **Decision:** A new `billing` feature sells Starter and Growth through Razorpay's hosted payment
  pages (Payment Links API). We save an order first, with the price from the plan table. The plan
  starts when Razorpay confirms the payment: by its signed webhook, or when our backend asks
  Razorpay about the order. Both use the same check (page, amount, currency) and a one-row UPDATE
  that can only happen once. The founder's plan is their latest paid order that has not ended.
- **Why:** Razorpay for plans was the user's choice (docs/ANSWERS.md, row 82). With a hosted page no
  card or UPI details reach us, and no new package is needed (`httpx`). Asking Razorpay as well
  covers a lost webhook, and local testing, where webhooks can't reach the PC.
- **Consequence:** Razorpay takes a fee from each payment (no fixed monthly cost). Buying a plan while one is running replaces it, after the founder
  ticks a box. Refunds are made by hand in Razorpay and do not end the plan. Production refuses to
  sell a plan until its models are approved and `DAILY_SPEND_LIMIT_USD` is above 0. When an account
  is deleted, its payment rows stay without the person, as records of money received; Disha should
  confirm with its accountant how long to keep them.

## 2026-12-21: Privacy: hide at once, remove after 30 days, Clerk account deleted by the job
- **Decision:** A new `privacy` feature. A founder deletes a business (types its name) or the
  whole account (types DELETE). The data is hidden at once with `deleted_at`; for 30 days Disha
  can restore it from the command line; then a deletion job removes every row in every database,
  and for an account also the Clerk sign-in account through Clerk's Backend API
  (`CLERK_SECRET_KEY`). The job is a command (`python -m app.features.privacy.purge`), a dry run
  unless `run --apply`, capped at 100 businesses and 100 accounts per run, and never runs from an
  HTTP request. All hard-delete SQL for client data lives in `privacy/repository.py`. Consent
  refuses a deleted account (403), so it can't use the app during the 30 days. Deleting the
  account needs sign-in but not consent.
- **Why:** DPDP Act 2023 (erasure on request) and Rule 0. The 30 days protect against a mistaken
  delete (docs/ANSWERS.md, rows 76-78). One place for all deletion SQL means one place to review
  and one list to extend when a table is added.
- **Consequence:** Both developers review every change to the feature before merge. A new table
  with client data must be added to the job's lists. If Clerk fails, the user row stays and the
  next run tries again. The consent text does not yet mention the 30 days; changing it means a
  new `CONSENT_VERSION`, which makes every founder accept again (for Disha to decide). The KB,
  Object Storage and backups are added when they hold client data.

## 2026-12-18: Usage: tokens and cost per session, a daily limit on paid spending
- **Decision:** A new `usage` feature. A Meter wraps the model client for each session and counts
  every call's tokens per model; the session's usage is saved per model in `model_usage`, also
  after a failure. Prices live in `usage/config.py` (dollars per million tokens, Decimal); a
  model with no price can't be used. Paid spending is added to `daily_spend` (one row per day),
  and a session on paid models starts only while today's total is below
  `DAILY_SPEND_LIMIT_USD`, which is 0 by default (paid models off). Prepaid credit with
  auto-recharge off is the hard ceiling at the provider.
- **Why:** Rule 20 (record the cost of each session). Paid models must start costing only when
  paying founders use them, and a bug or a busy day must not run up a bill (docs/ANSWERS.md,
  row 72). A one-row daily total keeps the check fast and avoids adding up client rows.
- **Consequence:** The check runs before a session, so sessions running at the same moment can
  go over the limit by their own worst case (bounded by the token budget). One limit covers all
  providers for now. Deep research and quick tasks will use the same Meter when built.

## 2026-12-17: New plan table from Disha_plan2.pdf
- **Decision:** The plans follow `Disha_plan2.pdf` ("Case A"): Free, Starter ₹299, **Growth ₹599**
  (replaces the Pro pack; adds the CFO; same models as Starter), Pro monthly ₹2,999, Pro yearly ₹29,999.
  Free gets 3 quick tasks a day. Ad images are a new allowance. A ₹59 Growth token is added, and
  5 tokens of one type cost the price of 4.5, kept in paise as Decimal. The priority queue is only on
  Pro yearly. The full consulting fee is not shown in the app; the ₹99 call (₹9 with a promo code) stays.
- **Why:** The user's decision (docs/ANSWERS.md, rows 61-64).
- **Consequence:** `quotas` counts each kind in its own period (Free: sessions per week, quick tasks
  per day), read in one query. Still open: what Free keeps from "Included in every paid plan".

## 2026-12-04: Old `kb/` removed; the KB is rebuilt from scratch on `dev02`
- **Decision:** The imported RAG pipeline (`kb/`, 98 files, SAMPLE content only) is deleted on `dev02`. A new
  KB service is built from scratch in `kb/` on `dev02`, on top of the latest `dev01`, and reaches `main` later.
- **Why:** The old code was a stopgap: not structured to the current rules (security 21-40, slices) and
  out of date with the plans and backend. Keeping it next to the new one would cause confusion.
- **Consequence:** The old code stays in git history (before this commit). The backend talks to the new KB
  only through its API: `/retrieve` and `/embed` (docs/ANSWERS.md, row 74), later `/ask`, `/documents`, `/feedback` and `/privacy/*` (kb/CLAUDE.md).

## 2026-12-03: Memory: facts spotted in the verdict call, confirmed by the founder
- **Decision:** The Strategist's verdict call also returns a short summary and the facts it saw
  in the question (no extra model call). Facts come from a fixed list; code keeps one only if its
  value is in the founder's own words, and saves it as pending. Only confirmed facts reach the
  board. One `business_facts` table with a status (pending, confirmed, rejected, replaced)
  replaces the planned `pending_facts`. Search across past sessions waits for the KB service's
  embeddings; the KB itself is built by a teammate (`kb/`), and the backend only gets a client.
- **Why:** The user's answers (docs/ANSWERS.md, rows 55-58); rule 20 (no casual model calls) and
  "new facts are used only after the founder confirms them".
- **Consequence:** The rolling window is the last 4 verdict summaries. Decision tracking is not
  built yet.

## 2026-12-03: Boardroom: streamed sessions, code-checked verdicts, fail fast on limits
- **Decision:** `POST /api/sessions/{chat_id}/ask` streams server-sent events. The Strategist
  (`openai/gpt-oss-120b`) plans and writes the verdict; agents run at the same time; round 2
  only on paid plans; verdicts pass code checks (shape and traced numbers, one fix-up retry);
  the judge model waits for paid plans; a Groq 429 fails fast and the quota is given back.
  A clarifying question doesn't use up a board session.
- **Why:** The user's answers (docs/ANSWERS.md, rows 51-54), and Groq's free-tier limits
  (8,000 tokens a minute, 200,000 a day per model; open question 8, now answered).
- **Consequence:** Free capacity is about 12-20 sessions a day in total. Memory and the KB are
  not in the context yet (features 11 and later).

## 2026-12-03: Agents: httpx for model APIs, Presidio now, strict JSON findings
- **Decision:** Model APIs are called with httpx through our own small adapter (Groq first; most
  paid providers use the same OpenAI-style API). Personal details are removed with Presidio and
  spaCy `en_core_web_lg` before any model call, once per session. Each executive answers in a
  strict JSON shape; numbers come only from the calculators, which agents request by name.
  Prompts are drafts for Disha to review. Only the Free tier's model (`openai/gpt-oss-20b`) is
  approved; paid models wait for the user's yes.
- **Why:** The user's answers (docs/ANSWERS.md, rows 49-50). Rules 11, 17, 19 and 30.
- **Consequence:** About 1 GB more RAM on the VM for the spaCy model (loaded on first use). A
  smaller model (`en_core_web_md`, 32 MB) can replace it if memory is tight, at some cost in
  finding names.

## 2026-12-03: Quotas: plan allowances in Alpha, fair use in Redis, tokens with billing
- **Decision:** Plan allowances (what the founder paid for) are counted in Alpha, durable and
  checked in one MERGE. Free weeks run Monday to Sunday, India time. Fair use (10 sessions and
  30 quick tasks a day, Suggested) is counted in Redis (Valkey locally), short-lived. Tokens are
  built with billing. Production refuses to start without `REDIS_URL`; development without it
  counts in memory. A request that fails on our side gives its units back.
- **Why:** The user's answers (docs/ANSWERS.md, rows 46-48). Money-related counts must survive a
  Redis restart; daily fair-use counts don't need to.
- **Consequence:** `reserve()` and `refund()` are what the boardroom calls. Paid plans' periods
  need billing data (purchase date, billing date).

## 2026-12-03: Plans replace stages; one sessions DB
- **Decision:** The startup stage is removed. The founder's plan (Free, Starter, Pro pack, Pro monthly,
  Pro yearly, from `Disha_AI_Pricing_Draft_v4.pdf`) decides the agents, models and allowances; tokens buy
  extra sessions. A `plans` feature replaces `stages` (and the on-hold `pricing`). Session messages go to
  one `sessions` DB instead of `stage1`-`stage4`; more sessions DBs can be added later, spread by
  business. The `businesses` and `chats` migrations are rewritten without stage columns, because no
  database has run them. Values the PDF marks "Suggested" go into the plans config as editable defaults.
- **Why:** The user's decision (docs/ANSWERS.md, rows 40-43). The Free plan keeps the zero-budget rule;
  paid plans pay for paid models.
- **Consequence:** CLAUDE.md, BOARD.md, DATA_MODEL.md, ARCHITECTURE.md and SCREENS.md now describe plans.
  The `plans` feature replaced `stages` in the code the same day (stage-fit warnings, Deep mode
  and Arguers were removed with it; see open question 16). These earlier
  entries are replaced: "Stage is chosen per business", "Per-stage data lives in the feature that uses it",
  "Pricing on hold", and the stage parts of "Businesses" and "Sessions" below.

## 2026-12-01: Sessions: no Redis yet, 2,000-character questions
- **Decision:** Sessions find a chat's stage DB with one indexed Alpha query; Redis (and the
  1-hour cache in DATA_MODEL.md) comes with `quotas`. Founder questions are at most 2,000
  characters; stored board answers at most 6,000 (the 6 KB verdict). A business may have up
  to 1,000 sessions (`MAX_SESSIONS_PER_BUSINESS`, Claude's default; change if needed).
  Messages are numbered inside the INSERT, with a unique `(chat_id, seq)` constraint. There
  is no public "post a message" endpoint: the boardroom (feature 9) writes messages.
- **Why:** The user chose both (docs/ANSWERS.md, 15 and 16). Rule 39: measure before
  adding a cache. 2,000 characters is about 500 tokens of the 8,000-token budget.
- **Consequence:** Stage-DB migrations run once per stage DB with `-x db=stageN`.

## 2026-12-01: Businesses: fixed industry list, 20 per founder, create and read only
- **Decision:** Industry is a fixed list using the KB's sector names (agritech, consumer-brands,
  edtech, fintech, food-beverage, healthtech, saas-software, services, social-impact,
  manufacturing, logistics, travel-hospitality, media-content, other). A founder may have up
  to 20 businesses (`MAX_BUSINESSES_PER_USER`). The form's "number of employees, including
  founders" is stored as `team_size`, the same name the stage-fit check uses. This feature
  creates, lists and reads; editing, stage changes and deleting come later.
- **Why:** The user chose both (docs/ANSWERS.md, 13 and 14). Matching names let the KB boost
  advice for the founder's sector. A limit stops one account from filling Alpha.
- **Consequence:** Adding an industry means adding it to the enum and the labels in
  `businesses/`. Stage changes need `stage_history` and the "old chats stay put" rule.

## 2026-12-01: Consent records are added, never changed
- **Decision:** Each consent choice is a new row in `consent_records` with the text version.
  The latest row is the founder's current choice. A new text version means everyone accepts
  again. Anonymised use is opt-in. Later features put `consent.service.require_consent` on
  their endpoints. The consent wording is a draft until Disha approves it.
- **Why:** DPDP asks for consent that is informed, specific and as easy to withdraw as to
  give, and for a way to show what was agreed. Adding rows keeps that history without updates.
- **Consequence:** The consent check is one indexed Alpha query per request until Redis
  caching arrives (with `sessions`). The wording mentions that Clerk may store accounts
  outside India; open question 2 decides whether that stays.

## 2026-12-01: Sign-in on every endpoint; minimal user table
- **Decision:** The backend checks Clerk session tokens itself with PyJWT and Clerk's public key
  (no Clerk SDK, no call to Clerk per request). Every endpoint needs sign-in except
  `/api/health`, including stages and calculators. The Alpha `users` table holds only the Clerk
  user ID, `created_at` and `deleted_at`; name, email and phone stay in Clerk.
- **Why:** Deny by default (rule 23). PyJWT is small and uses the `cryptography` package we
  already had. Keeping no copy of names or emails means less personal data to protect and
  delete (DPDP).
- **Consequence:** A feature that needs a founder's email (for example `consultant`) reads it
  from Clerk then. Testing in Swagger needs a fresh Clerk token. The `users` table in
  DATA_MODEL.md is smaller than first planned (`plan` comes with `pricing`).

## 2026-12-01: Database access: python-oracledb at runtime, Alembic for migrations
- **Decision:** The API runs SQL through python-oracledb directly (async pools, thin mode), behind
  the `Database` port in `app/core/ports.py`. SQLAlchemy is used only by Alembic for migrations.
  Each logical database has `DB_<NAME>_DSN`, `_USER` and `_PASSWORD`. Statements are checked
  before they run (no DDL, no UPDATE/DELETE without WHERE, row limits on lists). Each statement
  commits on its own (autocommit), since there are no multi-statement transactions yet.
  Downgrades are turned off: a mistake is fixed with a new forward migration.
- **Why:** Hand-written SQL with bind variables is the simplest to read (like JDBC) and the
  fastest; an ORM would add a layer we don't need. Alembic gives versioned, reviewed schema
  changes. Downgrades can drop data (Rule 0).
- **Consequence:** A feature that needs a transaction across several statements adds it to the
  port when it is built. The backend has no `DB_KB_*` settings; it reaches the KB through the
  `kb/` service.

## 2026-11-30: Security baseline, secure by default
- **Decision:** The backend follows OWASP ASVS 5.0 Level 2, the OWASP API Security Top 10 and Top 10 for
  LLM Applications, NIST SSDF, NIST CSF 2.0, CISA Secure by Design and CIS Benchmarks (CLAUDE.md rules
  21-33). With no settings the app runs as production: API docs off, JSON logs, no cross-origin access,
  HSTS on. Developers set `APP_ENV=development`. One middleware (`app/core/security.py`) handles body
  limits, request IDs, security headers, clean errors and the request log. Ruff runs its bandit security
  rules on every lint. Performance and simple-code rules (34-40) were added at the same time.
- **Why:** We will hold founders' business data and handle money. With secure defaults, a missed setting
  can't open the API by accident.
- **Consequence:** Locally, `/docs` needs `APP_ENV=development`. Every security change is listed in
  `docs/SECURITY_UPDATES.md`. The Stage API now returns Deep mode as one `deep` object (or null) instead
  of three fields.

## 2026-11-30: Pricing on hold
- **Decision:** `pricing` waits until the team decides the prices. Every other feature is built and tested
  first. `quotas` starts with limits from settings and reads plans from `pricing` once it exists.
- **Why:** The prices are not decided, and we don't invent numbers (rule 7).

## 2026-11-30: Calculator rules
- **Decision:** `calculators` does all money maths (rule 19) with these rules:
  - Inputs are per month, in rupees. Percentages are typed as whole numbers: 5 means 5%.
  - Maths runs on exact `Decimal` values; only the final result is rounded.
  - Results round half up to 2 decimals (2.345 -> 2.35). Break-even units always round up (41.3 -> 42).
  - When a result would be meaningless (0% churn, negative margin, no revenue, 0 new customers, not
    burning cash), it says it can't be calculated and why. Nothing is guessed: 0% churn asks the founder
    for an expected churn.
  - Gross margin and contribution per unit still show negative values, because those are real answers
    (each sale loses money). Results built on a negative margin (LTV, LTV:CAC, CAC payback, break-even)
    can't be calculated.
  - Only maths. No "good" or "bad" thresholds in code; those are advice and belong in the KB.
  - Every input has limits: money at most 13 whole digits (below ₹10 lakh crore) and 2 decimals,
    percentages at most 2 decimals, up to 100 crore customers. Rounding uses 50-digit precision, so
    even the largest allowed inputs can't overflow or crash.
- **Why:** The AI must never make up numbers, and the same inputs must always give the same answer.
- **Consequence:** Values are JSON strings such as `"2.35"` so no precision is lost; the frontend
  parses them.

## 2026-11-30: Per-stage data lives in the feature that uses it
- **Decision:** `stages` keeps only the stage table, in one file. Per-stage prompts live with the agent
  that uses them (`agents/<agent>/prompts/<stage>.md`; the Strategist's in `boardroom/prompts/<stage>.md`).
  Per-stage plans and prices go in a new `pricing` feature (on hold until prices are decided; see
  "Pricing on hold").
- **Why:** Things that change together stay together. `stages` stays small and stable because many
  features depend on it, and pricing can be reworked or removed in one folder (slice rule 5).
- **Consequence:** Prices are demo values until Disha confirms them (rule 7). Taking payments is not
  part of `pricing` and needs a separate yes, since payment gateways charge a fee per payment (rule 3).

## 2026-11-30: Clerk for auth; backend folder structure created
- **Decision:** Sign-in uses Clerk (free tier), as in the prototype, not FastAPI JWT + Authlib. The backend
  verifies Clerk session tokens in the `users` feature (named `users`, not `auth`, since Clerk does sign-in) through a `clerk/` adapter; Alpha keeps our own user
  and business rows keyed by the Clerk user ID. `backend/` now has one empty folder per feature and adapter
  (`backend/README.md`); features are built one at a time when the user asks.
- **Why:** Clerk was already used in the prototype and saves building sign-in, sessions and Google login.
- **Consequence:** Clerk's free-tier user limit becomes a limit to watch. Data location is open question 2.

## 2026-11-29: Vertical slices in every part of the repo
- **Decision:** `backend/` and `frontend/` are organised by feature, like `kb/`: one folder per feature,
  features talk only through `service.py` / `index.ts`, external services behind ports and adapters with fakes.
  Layout and rules are in CLAUDE.md, "Code structure".
- **Why:** Scales over the long term and stays flexible: features can be added, changed or removed alone, and
  infra (accounts, DBs, models) can be swapped by config.

## 2026-11-29: RAG pipeline moved into this repo as `kb/`; KB DB on Account C
- **Superseded on 2026-12-04** (entry above): the imported KB was removed and rebuilt from scratch; it is
  called with HMAC-signed requests, not `X-API-Key`. The KB DB location (Account C) still stands.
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
