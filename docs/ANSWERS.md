# Answers log

Every question Claude asked and the answer the user gave, newest first, so the user can
recheck them later. Each entry says where the answer was applied. Claude adds a row every time
the user answers a question or gives a decision in chat.

| # | Date | Question | Answer | Applied in |
|---|---|---|---|---|
| 16 | 2026-12-01 | Longest question a founder may ask in one message? (2,000 / 4,000 / 1,000 characters) | **2,000 characters** (about 500 tokens) | `sessions` feature |
| 15 | 2026-12-01 | When to add Redis to cache the session-to-stage-DB lookup? (later with quotas / now) | **Later, with quotas** (feature 7); sessions looks it up in Alpha directly | `sessions` feature, DECISIONS.md |
| 14 | 2026-12-01 | How many businesses may one founder create? (20 / 5 / no limit) | **20 per founder**, as a setting (`MAX_BUSINESSES_PER_USER`) | `businesses` feature, `core/config.py` |
| 13 | 2026-12-01 | Which list should the Industry dropdown accept? (starter list / free text) | **Starter list:** agritech, consumer-brands (D2C), edtech, fintech, food-beverage, healthtech, saas-software, services, social-impact, manufacturing, logistics, travel-hospitality, media-content, other | `businesses/config.py` |
| 12 | 2026-12-01 | Once sign-in works, should stages and calculators require it? (require / keep stages public / keep both public) | **Require sign-in.** Only `/api/health` is public | `main.py` |
| 11 | 2026-12-01 | What should the Alpha users table store? (only Clerk user ID / also name and email) | **Only the Clerk user ID** (plus created and deleted dates) | `users` migration, DECISIONS.md |
| 10 | 2026-12-01 | Which token library for Clerk sign-in? (PyJWT / Clerk SDK) | **PyJWT 2.15.1** | `pyproject.toml`, `adapters/clerk/` |
| 9 | 2026-12-01 | May I add oracledb 26.2.0 and alembic 1.20.1 for the DB foundation? (both / only oracledb / not yet) | **Add both and build** | `pyproject.toml`, DB foundation |
| 8 | 2026-11-30 | Pricing: build now or later? (said in chat) | **Later.** On hold until the team decides prices; build every other feature first | `backend/README.md`, DECISIONS.md |
| 7 | 2026-11-30 | Calculator rules (said in chat) | churn 0 asks the founder; break-even units round up; money rounds half up; 5 means 5%; negative margin "can't be calculated" | `calculators`, DECISIONS.md |
| 6 | 2026-11-30 | Number format: Indian (lakh) or American? (said in chat) | **Indian grouping**, for example ₹25,00,000 | `core/formatting.py` |
| 5 | 2026-11-30 | A leftover server worker was running on port 8000. Stop it? | **Stop it** | one-time action; port-8001 rule added to CLAUDE.md |
| 4 | 2026-11-30 | uv (the Python package tool) was missing. Install it? | **Install uv** | local machine |
| 3 | 2026-11-30 | Testing process (said in chat) | Build one feature, test it, build the next only after approval; written into CLAUDE.md for all agents | CLAUDE.md "Feature loop" |
| 2 | 2026-11-30 | Why an `auth` folder if Clerk does sign-in? Rename to `users`? (said in chat) | **Yes, rename to `users`** | `backend/app/features/users/` |
| 1 | 2026-11-30 | Auth provider and git workflow (said in chat) | **Clerk** for sign-in; commit and push only to `dev01`; merged branches deleted when the user says so | DECISIONS.md, CLAUDE.md |
