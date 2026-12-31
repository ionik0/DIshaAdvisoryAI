# Screens and user flows

Source: "Disha Platform — Interface Walkthrough" (6 screens). Top nav on every page: Dashboard, All Sessions,
Pricing, Personalised Call, avatar. Visual style: light warm background, serif display headings, black pill
buttons, small illustrated agent avatars.

**Current build (2026-12-25):** the frontend uses the Swiss style instead (DECISIONS.md, 2026-12-22 and
2026-12-25): a left sidebar (Home, Businesses, All sessions, Plans, My usage, Personalised Call, Account)
that folds to icons on wide screens and slides in on phones, a top bar with the light/dark button and
the account button. On a business or session page the sidebar also shows "This business": **New
session**, Business overview, and the business's latest 12 sessions grouped by day. Footer: the
disclaimer and "Disha Startup Advisory".

**Design rules (2026-12-25, DECISIONS.md "Founder website design"):** Swiss minimalist. Black, white,
cream bands, Helvetica (Light 300 for big headings, Medium 500 for labels), square corners, no shadows,
a 2px black rule opening each section, 1px grey row dividers. One signal red, only for "Not viable",
errors and the "working now" dot. Labels on the left 4 of 12 columns and content on the right 8
(`.split`), one column on phones. Numbers use fixed-width digits (`.num`). Motion: the progress line and
fade-ins only, both off when the phone asks for reduced motion.

## 0. Home (built 2026-12-25)
One page for everyone. "Disha Startup Advisory", "A board of advisers for your first business.", "Ask one
question. A board of AI executives discusses it. You get one answer with a verdict.", **Start free →**
(the businesses page, which asks signed-out visitors to sign in) and **See the plans**. Beside it a line
drawing: Your question → Strategist → six executives → One verdict. Then a cream band "How a session
works" (1 Ask, 2 The board discusses, 3 One verdict) and four rows: Numbers from code, Free to start,
You control your data (delete at any time, removed for good after 30 days), A person when you need one.

**Sign-in and sign-up (built 2026-12-25):** our own pages `/sign-in` and `/sign-up`: a note on the left
("Welcome back..." / "Free to start...", a link to the other page), Clerk's form on the right. Signed-out
visitors to a founder-only page are sent here. Clerk's form stays light in dark mode.

**All sessions (built 2026-12-25, `/sessions`):** every session of every business, grouped by day
(Today, Yesterday, a date) on the left, each row with the title, the business name and the time.
The backend has no single endpoint for this yet, so the page asks for each business's sessions at once.

## 1. Dashboard (the original design; the built app uses Home and Businesses instead)
- Greeting ("Good evening, {first name}.").
- Profile card: avatar initial, name, email, counts of Businesses and Sessions.
- Links: All Sessions (previous and new boardroom sessions), Personalised Call.
- "Owned startups and businesses" panel ("Each business keeps its own sessions") with **+ New business**.
- Empty state: "No businesses yet", "+ Create a business".

**Built 2026-12-25 (`/businesses`, "Your businesses"):** "Each business keeps its own sessions." and
**+ New business**; one row per business (name large, industry, size and team, an arrow). The form opens
under the list with Cancel; with no businesses it opens at once as "Tell the board about your business".

## 2–3. New business (one form)
Heading "Tell the board about your business". The startup-stage cards were removed on 2026-12-03: the
founder's plan now decides who sits on the boardroom (see [BOARD.md](BOARD.md)).

- Business name (placeholder "e.g. Kulhad Co."), Industry (select).
- Business size: Solo founder / Micro / Small / Medium. Number of employees ("Including founders").
- Optional numbers: capital, users, paying users (used as business facts, not to pick agents).
- Cancel / **Create business**.

## 4. Business workspace
- Business name, industry, size, headcount (e.g. "SaaS / Software · Small · 50 people"), and the founder's plan chip.
- New Session card: "{Plan} boardroom", the plan's agent list, sessions left,
  **Start new session →**.
- Previous Sessions list (empty: "No sessions yet.").

**Built 2026-12-25:** name large, then industry, size and details. A cream "{Plan} boardroom" card: the
plan's board (Strategist first), "N of M sessions left, refills ...", an optional title and **Start new
session →**. Then Sessions grouped by day, Business facts, Your files and Delete this business.
On Pro the sessions line adds "(N carried over)", and once the month's sessions are used it says
"Month's sessions used: now on standard models". (The Quick question box was removed on 2026-12-25.)

## 5. Boardroom session
- Left sidebar: current business + plan, **+ New session**, previous sessions grouped by day, links to
  Dashboard, All sessions, Personalised Call.
- Main: the plan's agents laid out around the Strategist with role captions; agents animate as they work
  (progress arrives over SSE).
- Composer: "Ask your board a question…", Docs (upload), Voice, **Submit Query**.
- Footer disclaimer: "Decision support, not professional advice. Check important decisions with an expert."

**Built 2026-12-25 (final design, step 1):**
- **Standard models note (Pro):** when the month's premium sessions are used, a small grey line
  above the progress rows says the session runs on standard models and that they refill next plan
  month.
- **The board at work:** a status line ("Planning who should answer", "The board is analysing your
  question", "The board is discussing what each found", "Writing one answer"), a thin progress line,
  then one row for the Strategist and one per executive it picked: name, what it is doing
  (Analysing, Discussing, Finished, Could not answer in red) and a mark (red pulsing dot while
  working, ✓, ×). If the stream ends early the rows say "Stopped"; if the Strategist asks the founder
  something first, its row says "Asked you a question".
- **Verdict:** "Verdict", then the verdict word large (red for Not viable) with filled squares out of
  three and the confidence; the answer at 20px; "Board: Strategist, CFO, ...". Then, label left and
  content right: "The numbers" (each value large with its formula under it; a value that can't be
  worked out shows the calculator's reason), "Conditions" (numbered), "Follow-up question". Then tabs
  for Next steps, Risks, Assumptions and Pivot ideas with counts (empty ones left out). Then Helpful,
  Wrong, Copy, Make a branch and the disclaimer.
- **Ask box:** "Your question", the token choice if the founder has tokens, "N of 2000 characters",
  **Ask the board →**.
- The left session list is in the sidebar ("This business"). Earlier answers in a session show in the
  same verdict layout ("Verdict, 23 Dec 2026, 1:06 am"), from `GET /api/sessions/{chat_id}/verdicts`;
  an answer whose stored verdict can't be read shows as text with its buttons. After a new answer,
  the live verdict steps aside once the reloaded list shows it, so it is not shown twice.
- **Stable view (2026-12-25):** on Ask, the question appears straight away after the earlier
  messages and scrolls once to the top of the screen; the board rows and then the verdict appear
  under it without moving the page (the rows step aside when the verdict arrives). The ask box is
  below the conversation.
- **Your board (2026-12-25):** next to the session title (under it on phones), a box with one
  pixel-art mascot per member the plan seats, with its name and status (Ready, Waiting, Working,
  Done, Failed, Stopped, Sitting out). Working mascots hop and show the red dot, finished ones get a
  ✓, failed and unpicked ones go grey. See DECISIONS.md, "Board mascots".

## 6. Personalised Call
"Talk to a Disha consultant". Call card with consultant number and **Call** button (disabled until a real
number is configured: "Calling turns on once the real number is added"). Contact details card: phone, email,
and "Share your business name and plan when you get in touch…". Phone and email come from config, not code.
Built 2026-12-24 (`/call`, ANSWERS 113-115): also "Calls in your plan" (left this period, a business
picker, an optional note up to 500 characters, **Request my included call**, the business's requests
with **Cancel** while open) and "Extra call" (₹99, ₹9 with a promo code, **Book on Topmate** once the
link is set). Free sees "Your plan has no included calls" with a link to the plans page.

## 7. Buying a plan

**Built 2026-12-25:** "Choose who sits on your board" and one line on what a plan decides. Signed out:
"Sign in to see your plan and buy a plan or session tokens." Signed in: Your plan, Buy a plan, Buy
session tokens (as below). Then "Compare plans": one column per plan with its label, name, price large and
how it is paid; rows for board, models (Free models, Claude Sonnet 5, Claude Opus 5 (Strategist) and
Sonnet 5), sessions (Pro: "50 a month, then unlimited on standard models (fair use)"), deep
research, calls, ad images, seats, carry-over ("up to N, to the next month only"), discussion round
and uploads (✓ or –). Row labels stay in view when the table scrolls sideways on a phone.

- Plans page: the current plan and its end date, tokens left, a choice of the plans on sale (Starter, Growth,
  Pro monthly, Pro yearly), an optional college code, and **Pay with Razorpay**. With a paid plan running, a box must be ticked first: "Replace my
  Starter plan now. What is left on it is lost."
- Session tokens: choose 1 or 5 of a type, and **Pay with Razorpay**.
- With autopay on, the plan choice is replaced by **Turn off autopay**, which asks once more.
- Razorpay's own page: UPI or card. The autopay page opens in a new tab from our payment page.
- In a session, a founder with tokens can choose "one Starter board token (4 left)" for that question.
- Payment page (after paying): "Checking your payment...", then "Payment received", or "We have not received this
  payment yet... Do not pay twice." with **Check again**.

## 8. Admin site (Disha team only, `admin/`, built 2026-12-24, slices 1 to 3)
A separate website. Top bar: Overview, Founders, Calls, Activity, and the Clerk account menu.
- **Overview:** founders, active today (India time), new this week, on the Free plan now,
  businesses; then "Most bought": each plan and token board with purchases, founders who bought
  it, founders on it now and tokens bought, most bought first. "Call requests waiting" links to
  Calls.
- **Founders:** a search box (name or email) and a table of 20 a page, newest first: name and email,
  plan, due date, last seen, signed up, with tags "Account being deleted" and "Never accepted the
  terms". Previous and Next. Each name opens the founder page.
- **Founder page** (read only): email, Clerk user ID, signed up, accepted the terms, last seen,
  businesses; the plan (started, due date, autopay, tokens left); payments (started, what, amount,
  "Received" with the date or "Not paid yet", plan end, order ID). Each "Not paid yet" payment has
  **Check with Razorpay** (slice 2); the answer shows above the payments ("Razorpay has this
  payment. It is now recorded...", "Razorpay has no payment for this yet...", "...does not match
  this order... Look it up in the Razorpay dashboard"), and the page reloads when a payment was
  recorded. Below: "Autopay setups (Pro monthly)" (started, plan, each month, status "No month
  received yet", "On" or "Ended", with **Check with Razorpay** unless ended).
- **Calls** (slice 3): tabs **Open** (oldest first) and **Closed** (most recently closed first), 20
  a page. Each row: requested at, founder name and email (a link to the founder page), business,
  note, and either **Mark done** and **Cancel** (each asks once more: "Mark the call with ... as
  done? The call stays used." / "Cancel the request from ...? The call goes back to their plan.")
  or the closed status with its time. A line above the table says what was done. Without Clerk:
  "Names and emails are not available right now (Clerk)..."
- **Deletions** (slice 4): a line explains that a deleted business or account stays hidden 30
  days, then is removed for good, and to restore only when the founder asks. Tabs **Accounts**
  and **Businesses** (businesses deleted on their own), soonest removed first, 20 a page. Each
  row: founder name and email (a link to the founder page), businesses deleted with it (accounts)
  or business name, deleted at, removed after, and **Restore** (asks once more; for an account it
  says autopay stays off) or "Removed at the next run" past 30 days. A line above the table says
  "Restored." or "Not restored: " with the reason.
- **Activity:** when, which admin, what (opened the founders list, searched, opened a founder's
  page, checked a payment with Razorpay, marked a call request done, cancelled a call request,
  restored a deleted business or account) and which founder.
- **AI evaluations** (`/evaluations`) shows the last published software run, seven days of
  boardroom outcomes, model calls, tokens, mean time and Helpful/Wrong submissions. Today
  and 7 days use India time. Busy overlaps with session outcomes. The saved answer table
  filters by role and result. Refresh reads current data. Download JSON exports all rows.
  Missing or invalid reports and unavailable Redis are labelled separately.
- Someone not on the admin list sees "Not found" on every page.

## Not yet designed
Privacy policy and terms pages: they wait for Disha's text (QUESTIONS_FOR_LATER 23). Every other
screen got its final design on 2026-12-25.
