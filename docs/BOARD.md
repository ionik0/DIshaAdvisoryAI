# The boardroom: agents, context and request flow

## Stages and agents

The business's stage (chosen per business at creation) decides which agents the Strategist may call.
This table is the source of truth; implement it as **one config** that the orchestrator and the frontend
(stage cards, boardroom view) both read. It lives in `backend/app/features/stages/config.py` and is
served at `GET /api/stages`; change the code and this table together.

| Stage | Capital | Team | Users / paying | Agents available | Max agents per query | Debate |
|---|---|---|---|---|---|---|
| 1. Ideation | ₹0–10L | 1–5 | 0–100 users | Strategist, CMO (market research mode), Funding Finder | 3 | None; Strategist reviews |
| 2. MVP / Validation | ₹0–25L | 2–10 | 100–5,000 users | Strategist, CMO, CFO, Funding Finder | 4 | None; Strategist reviews |
| 3. Early Traction | > 0 | 10–50 | 5,000–1L paying | Strategist, CEO, CFO, COO, CMO, CCO | 6 | One cross-check round |
| 4. Scaling | > 0 | 50–500+ | 1L–10M+ paying | Same 6; **Deep** mode pairs each executive with an Arguer | 6 normal, 11 Deep | Normal: cross-check; Deep: Arguer pairs + rebuttal |

The stage is selected by the founder when creating the business. If the numbers entered don't fit the stage,
the app shows a soft warning and lets them continue.

Flow per query: **Strategist plan (picks only the executives this question needs, from the stage's set) →
those agents in parallel → [cross-check / Arguer rebuttal] → Strategist verdict** → the founder gets one
consolidated answer. Specialists never answer the founder directly.

## Verdicts

- **Viable**: with a plan.
- **Viable with conditions**: with the conditions and a plan.
- **Not viable**: a hard stop. Pivot suggestions (max 3) only if the founder asks for them.

## Agent roles

- **Strategist**: always the same central coordinator (only its mascot changes per stage). Plans, picks
  executives, reviews findings, writes the verdict.
- **CMO**: customers, pricing, marketing and market research. The Stage 1 "market researcher" is the same agent
  with a market-research prompt.
- **CFO**: margins, runway, break-even, unit economics, using calculation tools. In stages 3–4 can query the
  scheme database too.
- **Funding Finder**: funding, eligibility, government schemes, investors, hackathons.
- **CEO, COO, CCO** (stages 3–4): strategy; operations and hiring; sales and partnerships.
- **Arguer** (Stage 4 Deep only): challenges one executive's findings, then a rebuttal round.

## Execution modes

- **Non-Premium**: one model call per executive does research and then validation in sequence.
- **Premium**: two calls per executive, one researches and one independently validates. More accurate, slower,
  more tokens, charged separately.

Pricing model: stage-based tiers plus Deep credits. Any pricing numbers in the app are demo data until Disha
confirms real ones.

## Models

Every box above is one model call made by the orchestrator on VM-A. Groq free tier (about 30 requests/min,
1,000 requests/day and 200K tokens/day per model):

- Strategist: `openai/gpt-oss-120b`
- Specialists and guardrails: `openai/gpt-oss-20b`
- Both accept `reasoning_effort` (low / medium / high).
- `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` were shut down on 16 Aug 2026. Never use them.

Model names come from config, never hardcoded. Spread agents across models so each stays inside its per-model
limits. Every agent's working state is written to the business's stage DB.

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
r.expire(key, 86400)    # if Redis loses it, rebuild from the stage DB
```

The newest full response comes from the stage DB (`ORDER BY seq DESC FETCH FIRST 1 ROW ONLY`). If Redis is
empty, rebuild the window from the last four `verdicts` rows.

## Request flow

1. **Client.** Founder types or speaks a question in the Next.js app; the browser calls the API domain.
   Voice is recorded in the browser and uploaded.
2. **Edge.** Cloudflare terminates TLS, filters attacks, rate-limits by IP, forwards to VM-A.
3. **Proxy.** Caddy sends `/api/*` to FastAPI. No frontend code runs on the VM.
4. **Auth and quota.** FastAPI verifies the Clerk session token, then daily/monthly quota in Alpha.
5. **Voice.** Audio goes to Groq Whisper; the transcript returns to the client for confirmation.
6. **Guardrails.** Presidio redacts IDs; a small Groq model classifies the request.
7. **Context.** Resolve the chat's stage DB via Alpha; load business profile (Alpha), rolling window and chat
   summaries (stage DB), and vector-search knowledge and document chunks (KB).
8. **Board.** Strategist plans; allowed executives run (spread across models); tools compute all numbers;
   Tavily supplies sources.
9. **Verdict and check.** Strategist returns the verdict; code checks and a judge model verify it.
10. **Stream.** Progress and answer stream to the browser over SSE; the browser speaks the summary with the
    Web Speech API.
11. **After.** A Celery job (Redis on A, worker on B) saves the chat to its stage DB, summarises it, extracts
    facts, embeds the summary, and logs usage to Maintenance.

## Memory

1. **Business profile**: structured facts (industry, stage, revenue, team size, target market, pricing, goals).
   Built at onboarding, updated by a cheap extraction step after each chat, editable by the founder.
   New facts stay in `pending_facts` until the founder confirms them.
2. **Session memory**: a summary of each past session, embedded so past discussions can be retrieved.
3. **Decision tracking**: which recommendations the founder acted on, with follow-up on outcomes.

## Quality rules

- Strict output schemas for every agent and the verdict (recommendation, reasoning, assumptions, risks,
  confidence, data needed); reject and retry on schema failure.
- Ask clarifying questions when the input is too vague to judge.
- All numbers come from tools, never from model text.
- Every verdict passes code checks and a judge model before it is shown.
- UI footer on every session: "Decision support, not professional advice. Check important decisions with an expert."
