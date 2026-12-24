# Screens and user flows

Source: "Disha Platform — Interface Walkthrough" (6 screens). Top nav on every page: Dashboard, All Sessions,
Pricing, Personalised Call, avatar. Visual style: light warm background, serif display headings, black pill
buttons, small illustrated agent avatars.

**Current build (2026-12-22):** the development frontend uses the Swiss style instead (DECISIONS.md,
2026-12-22): a left sidebar (Home, Businesses, Plans, My usage, Account) that folds to icons, a top bar with
the light/dark button and the account button, black and white with cream bands, Helvetica, square corners.

## 1. Dashboard
- Greeting ("Good evening, {first name}.").
- Profile card: avatar initial, name, email, counts of Businesses and Sessions.
- Links: All Sessions (previous and new boardroom sessions), Personalised Call.
- "Owned startups and businesses" panel ("Each business keeps its own sessions") with **+ New business**.
- Empty state: "No businesses yet", "+ Create a business".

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

## 5. Boardroom session
- Left sidebar: current business + plan, **+ New session**, previous sessions grouped by day, links to
  Dashboard, All sessions, Personalised Call.
- Main: the plan's agents laid out around the Strategist with role captions; agents animate as they work
  (progress arrives over SSE).
- Composer: "Ask your board a question…", Docs (upload), Voice, **Submit Query**.
- Footer disclaimer: "Decision support, not professional advice. Check important decisions with an expert."

## 6. Personalised Call
"Talk to a Disha consultant". Call card with consultant number and **Call** button (disabled until a real
number is configured: "Calling turns on once the real number is added"). Contact details card: phone, email,
and "Share your business name and plan when you get in touch…". Phone and email come from config, not code.
Built 2026-12-24 (`/call`, ANSWERS 113-115): also "Calls in your plan" (left this period, a business
picker, an optional note up to 500 characters, **Request my included call**, the business's requests
with **Cancel** while open) and "Extra call" (₹99, ₹9 with a promo code, **Book on Topmate** once the
link is set). Free sees "Your plan has no included calls" with a link to the plans page.

## 7. Buying a plan (first version, not the final design)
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
- Someone not on the admin list sees "Not found" on every page.

## Not yet designed
The final look of the Plans page, All Sessions page, sign-in / sign-up, verdict rendering inside a session.
