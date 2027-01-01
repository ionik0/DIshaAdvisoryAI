# admin

## AI evaluations

Open `/evaluations` after admin sign-in. Set `EVALUATION_SNAPSHOT` on the admin **API**
to the report path described in [the evaluation guide](../evals/README.md).
Production activity uses the same Redis instance and logical database as the founder API.
Use separate environments for testing and production. Development without Redis shows
monitoring as unconfigured. Report and monitoring failures are displayed independently.
The JSON export includes the whole displayed data set, even with filters active.
The browser never starts tests, calls a model or connects directly to Redis.

The admin dashboard website, for the Disha team only. Next.js, with the same package versions as
`frontend/` (docs/ANSWERS.md, rows 119-126). It only calls the admin backend
(`backend/app/admin_main.py`) and never connects to a database.

Built (2026-12-24): slice 1, Overview, Founders (search and pages), one founder's page and the
Activity log; slice 2, "Check with Razorpay" on a founder's unpaid payments and autopay setups;
slice 3, the Calls queue (Mark done, Cancel); slice 4, the Deletions page (Restore).

```
admin/src/
  app/                  pages (thin, like frontend/): /, /founders, /founders/[id], /calls, /deletions, /activity
  proxy.ts              every page needs Clerk sign-in
  features/
    auth/               Clerk sign-in (copied from frontend/)
    overview/           founder counts and the most bought plans
    founders/           list with search, and one founder's page (Check with Razorpay)
    calls/              founders' call requests: Mark done, Cancel
    deletions/          deleted accounts and businesses waiting out 30 days: Restore
    activity/           which admin did what, and when
    usage/              later (folder only)
  shared/lib, shared/ui code used by two or more features (copied from frontend/)
```

## Run it on your PC

1. Start the admin backend from `backend/` (it reads the same `backend/.env`):
   `.\.venv\Scripts\python.exe -m uvicorn app.admin_main:app --reload --port 8010`
   - `ADMIN_USER_IDS=["user_..."]` in `backend/.env`: your own Clerk user ID (Clerk dashboard,
     Users, your account). Anyone not listed gets "Not found".
   - `CLERK_SECRET_KEY` in `backend/.env`: needed for the founders list, search and names. Without
     it those pages say names and emails are not available; the overview still works.
   - `CLERK_AUTHORIZED_PARTIES` must also list `http://localhost:3001`, the admin site's address.
2. From `admin/`: `pnpm install` once, then `pnpm dev` (http://localhost:3001). It forwards `/api/*`
   to the admin backend on port 8010 (`ADMIN_BACKEND_URL` to change it).
3. `admin/.env.local` (never committed) needs the same `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and
   `CLERK_SECRET_KEY` as `frontend/.env.local`.

Without Clerk: set `DEV_SIGN_IN=true` and `ADMIN_USER_IDS=["user_dev"]` for the admin backend and
`NEXT_PUBLIC_DEV_SIGN_IN=true` for the admin site. You are then the test admin `user_dev`.

Checks: `pnpm typecheck`, `pnpm build`.

## Rules

- A separate Vercel project. A private URL is not protection: the backend checks on every request
  that the signed-in person is on the admin list.
- The admin API runs as its own backend app from the same codebase; later it gets a limited
  database login.
- Never show or store more personal data than a page needs. Names and emails are read from Clerk
  on each request and never copied into our database.
