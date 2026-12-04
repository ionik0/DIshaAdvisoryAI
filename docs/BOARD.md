# The boardroom: agents, context and request flow

## Plans and agents

Stages were removed on 2026-12-03 (docs/ANSWERS.md, row 40). The founder's **plan** decides which agents
the Strategist may call, which models they run on, and what the founder gets. Source: `Disha_AI_Pricing_Draft_v4.pdf`.
This table is the source of truth; implement it as **one config** that the orchestrator and the frontend
(plan cards, boardroom view) both read, in the backend `plans` feature, served by API. Change the code and
this table together. Items marked (S) are "Suggested" in the PDF and can still change.

| Plan | Price | Agents | Models | Board sessions | Deep research | Quick tasks | Calls | Seats | Billing |
|---|---|---|---|---|---|---|---|---|---|
| Free | ₹0 | Strategist, CMO, Funding Finder | Free AI (Groq) | 3 a week | none | none | first call ₹9 with promo (₹99 without) | 1 | none |
| Starter | ₹299 once | + CCO | Better models (GPT-6 Sol for the Strategist, Sonnet 5.5 for CMO and FF, GPT-6.1 Terra for the CCO) | 7 (S) | 1 (S) | 5 (S) | 1 | 1 | one-time only |
| Pro pack | ₹999 once (S) | All 7 | Premium | 12 premium (S) | 3 (S) | 15 (S) | 2 (S) | 3 (S) | one-time |
| Pro monthly | ₹2,999 a month (S) | All 7 | Premium, then unlimited standard | 50 premium a month (S) | 10 a month (S) | unlimited, fair use (S) | 2 a month (S) | 3 (S) | autopay |
| Pro yearly | ₹29,999 a year (S) | All 7 | Premium, then unlimited standard | 50 premium a month (S) | 12 a month (S) | unlimited, fair use (S) | 2 a month + quarterly 60-min review (S) | 5 (S) | autopay |

"All 7" = Strategist, CMO, CFO, Funding Finder, CEO, COO, CCO.

- **One-time packs** give everything at once and never refill. Unused premium sessions expire after
  6 months (S). Monthly and yearly refill on the billing date; up to 10 (monthly) or 15 (yearly) unused
  premium sessions carry over (S).
- **Tokens:** 1 token = 1 board session of its type, bought once, no autopay ever. ₹19 = the Free 3-agent
  board; ₹49 = the Starter board (S); ₹79 = one premium Pro session (S). Plan sessions are used first, then
  a matching token, always after asking. A higher token can run a lower session, never the reverse.
  A failed session gives its token back. Valid 6 months (S).
- **Fair use** (S): at most 10 sessions and 30 quick tasks per seat per day.
- **Extra call** ₹99 (₹9 with a promo code). Consulting (₹10k to ₹1L) is invoiced directly, outside the app.

**One session = one question answered by the board** (S): the founder asks one main question (up to
2,000 characters, text or voice, documents if the plan allows) → the Strategist plans and picks only the
agents needed, from the plan's set → **round 1:** those agents analyse in parallel → **round 2:** they
discuss (paid plans only; on Free the Strategist settles disagreements in its verdict call,
docs/ANSWERS.md row 51) → the Strategist gives one answer with a verdict, plus one short follow-up.
Specialists never answer the founder directly. Built in `backend/app/features/boardroom/`.

Groq free tier (official limits): 30 requests a minute, 1,000 a day, **8,000 tokens a minute and
200,000 tokens a day per model**, shared by all founders. A Free session uses about 4 calls (plan,
1-2 agents, verdict), so Free capacity is roughly 12-20 sessions a day in total. A 429 fails fast
with "the board is busy" and the quota is given back (row 54).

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
- **CCO**: sales and partnerships (Starter and Pro).
- **CEO, COO** (Pro): strategy; operations and hiring.

## Session types

- **Board session**: one question answered by the board (above). Premium or standard depends on the plan
  and on how many premium sessions are left.
- **Deep research** and **quick tasks**: separate allowances per plan (table above). What each does is
  still to be designed.

Any prices in the app come from the `plans` config, which follows the PDF. Items marked (S) stay
changeable until Disha confirms them.

## Models

Every box above is one model call made by the orchestrator on VM-A. Models come from the plan config,
never hardcoded. Founders on Pro may swap the model per agent between options of similar price
(docs/ANSWERS.md, row 35).

- **Free plan** (Groq free tier, about 30 requests/min, 1,000 requests/day and 200K tokens/day per model):
  Strategist `openai/gpt-oss-120b`; specialists and guardrails `openai/gpt-oss-20b`. Both accept
  `reasoning_effort` (low / medium / high).
- **Premium** (S): GPT-6 Sol, Claude Sonnet 5.5, Gemini 4 Hydrogen.
- **Standard** (S): GPT-6.1 Terra, DeepSeek V4-Pro on a non-China host, Nemotron 3 Ultra, or Groq free when
  it has spare capacity.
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
6. **Guardrails.** Presidio redacts IDs; a small Groq model classifies the request.
7. **Context.** Resolve the chat's sessions DB via Alpha; load business profile (Alpha), rolling window and chat
   summaries (sessions DB), and vector-search knowledge and document chunks (KB).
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
  percentage and large number traced to the founder or a calculator (one fix-up retry). The judge
  model is added with paid plans (docs/ANSWERS.md, row 52).
- KB benchmark figures: a number that matches a `benchmarks[].value` returned by the KB's
  `/retrieve` call **in the same session** also passes the number check. Rules:
  - the source tag the KB gave it must be next to it in the verdict, in the form
    `[<Type>: <Source name>]`, for example "about 38.5% gross margin [Benchmark figures: Damodaran 2026]";
  - a figure marked `indicative: true` is written as "about" or "indicative";
  - a number from an earlier session, or one with no matching KB figure, still fails as before.
- Source tags: every passage or figure the board uses from the KB keeps the tag the KB returned,
  such as `[Case Studies: Genexis Biotech]` or `[Disha Method: The Disha Path]`, so the founder can
  see where it came from.
- UI footer on every session: "Decision support, not professional advice. Check important decisions with an expert."
