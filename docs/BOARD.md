# The boardroom: agents, context and request flow

## Plans and agents

Stages were removed on 2026-12-03 (docs/ANSWERS.md, row 40). The founder's **plan** decides which agents
the Strategist may call, which models they run on, and what the founder gets. Source: `Disha_plan2.pdf`
("Case A", 2026-12-16; it replaced `Disha_AI_Pricing_Draft_v4.pdf`, and the Pro pack became Growth;
docs/ANSWERS.md rows 61-64).
This table is the source of truth; implement it as **one config** that the orchestrator and the frontend
(plan cards, boardroom view) both read, in the backend `plans` feature, served by API. Change the code and
this table together. Every value can still change until Disha confirms it (`DRAFT = True`).

| Plan | Label | Price | Agents | Models | Board sessions | Deep research | Calls | Ad images | Seats | Billing |
|---|---|---|---|---|---|---|---|---|---|---|
| Free | | ₹0 | Strategist, CMO, Funding Finder | Free AI (Groq) | 3 a week | none | ₹99 each (₹9 with a promo code) | none | 1 | none |
| Starter | Ideation stage | ₹299 once, valid 3 months | + CCO | Better models (Claude Sonnet 5 on Amazon Bedrock, India-only, for the Strategist and every executive; ANSWERS 136) | 7 | 1 | 1 | 10 | 1 | one-time |
| Growth | MVP stage | ₹599 once, valid 3 months + 15 days | + CFO (5 agents) | Same better models as Starter | 10 | 2 | 1 | 15 | 1 | one-time |
| Pro monthly | Early traction stage | ₹2,999 a month | All 7 | Premium (Claude Opus 5 for the Strategist, Sonnet 5 for executives, on Bedrock, India-only); after the month's premium sessions, standard (Claude Haiku 4.5 for the whole board, ANSWERS 143) | 50 premium a month, then unlimited standard (fair use) | 10 a month | 2 a month | 30 a month | 3 | autopay |
| Pro yearly | All-in-one scaling | ₹29,999 a year, 1 month free (13 months of use) | All 7 | Same as Pro monthly; priority queue not built yet | 50 premium a month, then unlimited standard (fair use) | 12 a month | 2 a month + quarterly 60-min review, priority booking | 30 a month | 5 | one payment (UPI autopay stops at ₹15,000) |

"All 7" = Strategist, CMO, CFO, Funding Finder, CEO, COO, CCO. Each plan has everything in the plan
before it. The services each plan adds (market research, product planning, financial model and so on)
are listed in `plans/config.py` as display text; most are not built yet.

- **One-time packs** (Starter, Growth) give everything at once and never refill. Starter is valid for
  3 months, Growth for 3 months + 15 days (changed from the PDF's 6 months, docs/ANSWERS.md row 71).
  Pro yearly gives 1 month free: 13 months of use for the yearly price. Monthly and yearly refill on the billing date; up to 10 (monthly) or 15 (yearly) unused
  premium sessions carry over to the next month only, with no stacking (ANSWERS 144). Carried
  sessions are added to that month's 50. Pro monthly carries over only when autopay paid the next
  month without a gap (4 days of grace); Pro yearly carries over between the months of one purchase.
- **Tokens:** 1 token = 1 board session of its type, bought once, no autopay ever. ₹19 = the Free board;
  ₹49 = the Starter board; ₹59 = the Growth board; ₹79 = the Pro board. Buy 5 of one type for the
  price of 4.5 (₹85.50, ₹220.50, ₹265.50, ₹355.50; paise kept, Decimal). Plan sessions are used first,
  then a token, always after asking (the founder picks it for that question). A token always runs its own board, whatever the founder's plan is.
  A failed session gives its token back. Valid 6 months.
- **Fair use**: at most 10 sessions per seat per day, standard sessions included.
- **Extra call** ₹99 (₹9 with a promo code). The full consulting fee is not shown in the app.
- **Included in every paid plan** (PDF page 3): business memory, document upload, voice in English and
  Hinglish, deadline alerts, runway alerts, PDF and Excel downloads, decision log, read-only share link,
  one-click share. Open: what Free keeps from this list (business memory works on Free today).

**One session = one question answered by the board** (S): the founder asks one main question (up to
2,000 characters, text or voice, documents if the plan allows) → the Strategist plans and picks only the
agents needed, from the plan's set → **round 1:** those agents analyse in parallel → **round 2:** they
discuss (paid plans only; on Free the Strategist settles disagreements in its verdict call,
docs/ANSWERS.md row 51) → the Strategist gives one answer with a verdict, plus one short follow-up.
Specialists never answer the founder directly. Built in `backend/app/features/boardroom/`.

Groq free tier (official limits, cut in December 2026, ANSWERS 145): **10 requests a minute and
100 a day per model** (was 30 and 1,000), **8,000 tokens a minute and 200,000 tokens a day per
model** (unchanged), shared by all founders and by our own testing. A Free session makes 3-5 calls:
2-3 on `gpt-oss-120b` (plan, verdict, and one verdict fix-up when needed) and 1-2 on `gpt-oss-20b`
(the agents; Free has no discussion round). Tokens are still the tighter limit: about 10,000-13,000
tokens per session on each model gives roughly 12-20 Free sessions a day in total, while 100
requests would allow 33-50 on the Strategist's model. One verdict call (up to 7,500 tokens) nearly
fills a model's 8,000 tokens a minute, so about one Free session can finish per minute. A 429 fails
fast with "the board is busy" and the quota is given back (row 54). When Groq's `retry-after` asks
for more than a minute (a daily limit), the message says roughly how long to wait instead, for
example "Please try again in about 3 hours" (ANSWERS 146).

Not in the plan model (from the old stage design, now open): Arguers and Deep mode, the "market research
mode" of the CMO for early businesses, and stage-fit warnings.

## Verdicts

- **Viable**: with a plan.
- **Viable with conditions**: with the conditions and a plan.
- **Not viable**: a hard stop. Pivot suggestions (max 3) only if the founder asks for them.

## Agent roles

- **Strategist**: always the same central coordinator. Plans, picks executives, runs the discussion round,
  writes the verdict.
- **CMO**: customers, pricing, marketing and market research.
- **CFO**: margins, runway, break-even, unit economics, using calculation tools; can query the scheme
  database.
- **Funding Finder**: funding, eligibility, government schemes, investors, hackathons.
- **CCO**: sales and partnerships (Starter, Growth and Pro).
- **CFO** joins on Growth and Pro.
- **CEO, COO** (Pro): strategy; operations and hiring.

## Session types

- **Board session**: one question answered by the board (above). On Pro, a session is premium while
  the month's premium sessions last, then standard (same board, Claude Haiku 4.5); the page says so.
  Tokens always run their own board on its own models.
- **Deep research**: a separate allowance per plan (table above). What it does is still to be
  designed. Quick tasks and Quick questions were removed on 2026-12-25 (ANSWERS 142).

Any prices in the app come from the `plans` config, which follows the PDF. Every value stays
changeable until Disha confirms it.

## Models

Every box above is one model call made by the orchestrator on VM-A. Models come from the plan config,
never hardcoded. Founders on Pro may swap the model per agent between options of similar price
(docs/ANSWERS.md, row 35).

- **Free plan** (Groq free tier: 10 requests/min, 100 requests/day, 8K tokens/min and 200K tokens/day per model):
  Strategist `openai/gpt-oss-120b`; specialists and guardrails `openai/gpt-oss-20b`. Both accept
  `reasoning_effort` (low / medium / high). Every board call uses "low": hidden reasoning counts
  toward the 1,500 output tokens, and with the default the JSON got cut off (DECISIONS 2026-12-23).
- **Paid plans** (approved 2026-12-25, ANSWERS 136): **Amazon Bedrock with India-only routing.** Model IDs
  are India geographic inference profiles (`in.`), served from Mumbai and Hyderabad, so founders' questions
  stay in India. The Bedrock adapter refuses any other ID and any region outside India.
  - Starter and Growth: `in.anthropic.claude-sonnet-5` for the Strategist and the executives.
  - Pro: `in.anthropic.claude-opus-5` for the Strategist, `in.anthropic.claude-sonnet-5` for the executives.
  - Only India IDs that AWS itself shows are used. Claude Haiku 4.5 (cheaper) and OpenAI GPT-5.6 are also
    served in India; they can be added once their India IDs and prices are confirmed.
  - The earlier suggestions (GPT-6 Sol, Sonnet 5.5, Gemini, GPT-6.1 Terra, DeepSeek, Nemotron) are not
    served in India on Bedrock, so they are not used. Disha must confirm the plan text (QUESTIONS_FOR_LATER 22).
  - Billing: AWS bills Disha's bank account monthly by UPI AutoPay (up to ₹15,000 per debit); an AWS
    budget action can block Bedrock when the month's budget is reached.
- Paid model APIs cost money: each needs the user's explicit yes before it is added (CLAUDE.md rule 3).
- `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` were shut down on 16 Aug 2026. Never use them.

Model names come from config, never hardcoded. Spread agents across models so each stays inside its per-model
limits. Every agent's working state is written to the sessions DB.

> To verify before building the orchestrator: Groq's current per-model **tokens-per-minute** limits. One
> session makes 4–7+ calls of up to 8K tokens each, so a session only fits if calls are spread across models
> and/or queued. Record the result in DECISIONS.md.

## Token budget per call (hard limit: 8,000)

| Part | Tokens |
|---|---|
| System prompt and agent playbook | 2,000 |
| Business profile | 400 |
| Rolling window (1 full response 1,500 + 3 summaries 450 + 4 questions 200) | 2,150 |
| Long-term memory (2 older chat summaries, open decisions, digest) | 450 |
| Knowledge chunks (3 × ~330) | 1,000 |
| **Input total** | **6,000** |
| Output cap (one verdict) | 1,500 |
| Safety margin | 500 |

Verdict shown to user: up to 6 KB (~1,500 tokens). Verdict summary used in context: up to 0.6 KB (~150 tokens).
Full stored record (verdict + agent outputs): up to 60 KB, stored only, never sent whole.

## Cost control (usage feature, built)

| Layer | How |
|---|---|
| Per call | The token budget above; `max_tokens` is set in code on every call |
| Per session | The plan's board fixes the number of calls. Worst case: Starter 8 calls (48,000 in, about 10,800 out), Growth 10 (60,000 / 13,800), Pro 14 (84,000 / 19,800) |
| Per founder | Quotas: sessions per plan and fair use per day |
| Recorded | Tokens and cost per session and model (`model_usage`) |
| Per day | Paid models only while today's paid spending is below `DAILY_SPEND_LIMIT_USD` (0 = off) |
| Hard ceiling | AWS budget action that blocks Bedrock when the month's budget is reached (set up in the AWS account, not in code); billed monthly by UPI AutoPay |

## Rolling window of four responses

- Generating response N: response N−1 in full + summaries of N−4…N−2 + the four matching questions.
- After that, the oldest response leaves the window and is folded into the chat's running summary in
  `chat_summaries`. Nothing is lost.

Redis implementation (constant time):

```python
key = f"chat:{chat_id}:window"
r.lpush(key, json.dumps({"seq": seq, "q": question, "summary": summary_150t}))
r.ltrim(key, 0, 3)      # keep only the latest 4
r.expire(key, 86400)    # if Redis loses it, rebuild from the sessions DB
```

The newest full response comes from the sessions DB (`ORDER BY seq DESC FETCH FIRST 1 ROW ONLY`). If Redis is
empty, rebuild the window from the last four `verdicts` rows.

## Request flow

1. **Client.** Founder types or speaks a question in the Next.js app; the browser calls the API domain.
   Voice is recorded in the browser and uploaded.
2. **Edge.** Cloudflare terminates TLS, filters attacks, rate-limits by IP, forwards to VM-A.
3. **Proxy.** Caddy sends `/api/*` to FastAPI. No frontend code runs on the VM.
4. **Auth and quota.** FastAPI verifies the Clerk session token, then daily/monthly quota in Alpha.
5. **Voice.** Audio goes to Groq Whisper; the transcript returns to the client for confirmation.
   Whisper's free tier allows 100 requests a day (ANSWERS 145), shared by all founders, so the
   voice feature (not built yet) needs its own daily cap and a clear message when it is reached.
6. **Guardrails.** Presidio redacts IDs; a small Groq model classifies the request.
7. **Context.** Resolve the chat's sessions DB via Alpha; load business profile (Alpha), rolling window and chat
   summaries (sessions DB). After planning, the KB's `/retrieve` is called once per picked executive,
   at the same time, with the Strategist's standalone question (`kb_query`); each executive gets its
   own passages and figures with their tags. If the KB is down, the board goes on without it.
8. **Board.** Strategist plans; allowed executives run (spread across models); tools compute all numbers;
   Tavily supplies sources.
9. **Verdict and check.** Strategist returns the verdict; code checks and a judge model verify it.
10. **Stream.** Progress and answer stream to the browser over SSE; the browser speaks the summary with the
    Web Speech API.
11. **After.** A Celery job (Redis on A, worker on B) saves the chat to its sessions DB, summarises it, extracts
    facts, embeds the summary, and logs usage to Maintenance.

## Memory

1. **Business profile**: structured facts (industry, revenue, team size, target market, pricing, goals).
   Built at onboarding, updated by a cheap extraction step after each chat, editable by the founder.
   New facts stay in `pending_facts` until the founder confirms them.
2. **Session memory**: a summary of each past session, embedded so past discussions can be retrieved.
3. **Decision tracking**: which recommendations the founder acted on, with follow-up on outcomes.

## Quality rules

- Strict output schemas for every agent and the verdict (recommendation, reasoning, assumptions, risks,
  confidence, data needed); reject and retry on schema failure.
- Ask clarifying questions when the input is too vague to judge.
- All numbers come from tools, never from model text.
- Every verdict passes code checks before it is shown: its exact shape, and every money amount,
  percentage and large number traced to the founder or a calculator (one fix-up retry). A number
  one step of arithmetic away from those also passes, because the code works it out: a sum,
  difference, product or ratio of two of them, a ratio as a percentage, or one of them per day,
  week, month or year (ANSWERS 104). The judge model is added with paid plans (docs/ANSWERS.md,
  row 52).
- KB benchmark figures: a number that matches a `benchmarks[].value` returned by the KB's
  `/retrieve` call **in the same session** also passes the number check. Rules:
  - the source tag the KB gave it must be next to it in the verdict, in the form
    `[<Type>: <Source name>]`, for example "about 38.5% gross margin [Benchmark figures: Damodaran 2026]";
  - a figure marked `indicative: true` is written as "about" or "indicative";
  - a number from an earlier session, or one with no matching KB figure, still fails as before;
  - "next to it" means on the same line, at most 120 characters away (built 2026-12-22, backend
    `verdicts/numbers.py`); the tag counts with or without the KB's date. Numbers in passage text
    do not pass.
- Source tags: every passage or figure the board uses from the KB keeps the tag the KB returned,
  such as `[Case Studies: Genexis Biotech]` or `[Disha Method: The Disha Path]`, so the founder can
  see where it came from.
- UI footer on every session: "Decision support, not professional advice. Check important decisions with an expert."
