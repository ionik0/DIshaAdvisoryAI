# Screens and user flows

Source: "Disha Platform — Interface Walkthrough" (6 screens). Top nav on every page: Dashboard, All Sessions,
Pricing, Personalised Call, avatar. Visual style: light warm background, serif display headings, black pill
buttons, small illustrated agent avatars.

## 1. Dashboard
- Greeting ("Good evening, {first name}.").
- Profile card: avatar initial, name, email, counts of Businesses and Sessions.
- Links: All Sessions (previous and new boardroom sessions), Personalised Call.
- "Owned startups and businesses" panel ("Each business keeps its own stage and sessions") with **+ New business**.
- Empty state: "No businesses yet", "+ Create a business".

## 2–3. New business (one form, two sections)
Heading "Tell the board about your business". Copy: the stage you choose sets who sits on your boardroom; it is
saved with the business and every new session uses it automatically.

- Business name (placeholder "e.g. Kulhad Co."), Industry (select).
- Business size: Solo founder / Micro / Small / Medium. Number of employees ("Including founders").
- **Startup stage** (chosen once, used for every session): four cards (Ideation, MVP, Early Traction, Scaling),
  each with description, agent avatars and agent list from the stage config in [BOARD.md](BOARD.md).
- Cancel / **Create business**.

## 4. Business workspace
- Business name, stage chip, industry, size, headcount (e.g. "2 MVP · SaaS / Software · Small · 50 people").
- New Session card: "{Stage} boardroom", agent list, "The stage is already set for this business.",
  **Start new session →**.
- Previous Sessions list (empty: "No sessions yet.").

## 5. Boardroom session
- Left sidebar: current business + stage, **+ New session**, previous sessions grouped by day, links to
  Dashboard, All sessions, Personalised Call.
- Main: the stage's agents laid out around the Strategist with role captions; agents animate as they work
  (progress arrives over SSE).
- Composer: "Ask your board a question…", Docs (upload), Voice, **Submit Query**.
- Footer disclaimer: "Decision support, not professional advice. Check important decisions with an expert."

## 6. Personalised Call
"Talk to a Disha consultant". Call card with consultant number and **Call** button (disabled until a real
number is configured: "Calling turns on once the real number is added"). Contact details card: phone, email,
and "Share your business name and stage when you get in touch…". Phone and email come from config, not code.

## Not yet designed
Pricing page, All Sessions page, sign-in / sign-up, verdict rendering inside a session.
