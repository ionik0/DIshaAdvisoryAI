# frontend

A Next.js frontend (TypeScript, App Router) for trying the backend on your own computer. It uses
shadcn/ui components with Tailwind CSS v4, styled in the Swiss style (black and white, cream bands,
Helvetica, square corners, one signal red), a left sidebar, and a light/dark button in the top bar.
Every page has its final design (2026-12-25, docs/SCREENS.md "Design rules"); the privacy and terms pages
wait for Disha's text (docs/QUESTIONS_FOR_LATER.md, 23).

Sign-in uses our own pages, `/sign-in` and `/sign-up`, with Clerk's form inside (set in `proxy.ts` and
`AuthProvider.tsx`, so no extra setting is needed).

## Run it

1. Start the backend on port 8000 (see `backend/README.md`, "Manual testing on your PC").
2. Set up sign-in (below) in `frontend/.env.local` (never committed; `.env*` is gitignored).
3. From `frontend/`: `pnpm install` once, then `pnpm dev`.
4. Open http://localhost:3000.

The browser calls `/api/...` on the Next.js server, which forwards it to the backend
(`next.config.ts`; change the address with `BACKEND_URL`). So the backend needs no CORS settings.

## Sign-in

**With Clerk (normal).** Create a Clerk application (free tier) and copy its development keys.

`frontend/.env.local`:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | `pk_test_...` from Clerk, API keys |
| `CLERK_SECRET_KEY` | `sk_test_...` from Clerk, API keys (secret: never commit or share) |

`backend/.env` (same Clerk application):

| Variable | Value |
|---|---|
| `CLERK_JWT_KEY` | Clerk, API keys, "Show JWT public key" (PEM) |
| `CLERK_ISSUER` | the Frontend API URL, `https://<something>.clerk.accounts.dev` |
| `CLERK_AUTHORIZED_PARTIES` | `["http://localhost:3000"]` |

Signed out, the header shows **Sign in**; `/businesses`, `/sessions/...`, `/usage`, `/account` and
`/plans/paid/...` send you to sign in first. Every backend call carries your Clerk session token, which the backend checks.
Without keys, Clerk runs in its development "keyless" mode, but the backend can't check those
tokens, so calls answer "Please sign in".

**Without Clerk (quick local testing).** Put `NEXT_PUBLIC_DEV_SIGN_IN=true` in
`frontend/.env.local`, and `APP_ENV=development` plus `DEV_SIGN_IN=true` in `backend/.env`. Every
call then sends the development token `dev` as the test founder; Clerk is not loaded. Production
refuses this token.

If `pnpm` fails with "Cannot find matching keyid", your corepack is too old. Use
`E:\temp\npm-global\pnpm.cmd` (corepack 0.34.7 installed there) or update corepack.

## Pages

| Page | What it does | Needs the database |
|---|---|---|
| `/` | Links and notes | no |
| `/plans` | Your plan and tokens, buying a plan or tokens, turning autopay off, then the plan table, services and tokens | only for your plan and buying |
| `/plans/paid/[id]` | Where Razorpay sends you back: checks the payment every 3 seconds, about 10 times | yes, and the Razorpay keys |
| `/businesses` | Consent screen, your businesses, New Business form | yes |
| `/businesses/[id]` | One business: its sessions, its facts (confirm or reject), "Your files" (paid plans: upload, status, flagged lines, remove; checks every 5 s while a file is being read), and "Delete this business" (type its name) | yes, and `KB_URL` for files |
| `/sessions/[id]` | Messages, ask the board with live progress, the verdict, Helpful / Wrong buttons (optional note after Wrong), Copy, and Make a branch (opens a new session copied up to that answer) | yes, and `GROQ_API_KEY` |
| `/usage` | Sessions, deep research and consultant calls used and left (Pro: sessions carried over, and the standard-models note), fair use today | yes, and Redis |
| `/call` | Personalised Call: Disha's contact (Call turns on once the number is set), the plan's included calls left, request a call for a business with an optional note, cancel an open request, and the Topmate link for extra calls | yes |
| `/account` | Delete my account (type DELETE). No consent needed | yes |

## Structure

Vertical slices, like the backend: `src/features/<feature>/` holds `api.ts` (calls to the backend),
`types.ts`, `components/` and `index.ts` (the only file other code may import). `src/app/` has thin
pages only. `src/shared/` has code used by two or more features (`lib/api.ts`, `lib/useLoad.ts` for
loading data, `lib/useAction.ts` for a button or form that changes something: busy state, error
message, and a guard against a double click; `lib/format.ts`, `lib/utils.ts`, `ui/Status.tsx`, `ui/Field.tsx`, and the shadcn components in lower-case
files such as `ui/button.tsx` and `ui/sidebar.tsx`). `src/features/shell/` is the frame around every page:
the sidebar, the theme provider and the light/dark button. The colours, fonts and Swiss rules are in
`src/app/globals.css`. `src/features/auth/` wraps the app in Clerk and hands its
token to `lib/api.ts`; `src/proxy.ts` (Next.js 16's name for middleware) guards the private pages.

Everything from the backend, including model answers, is shown as text (React escapes it); the
code never uses `dangerouslySetInnerHTML`.

Commands: `pnpm dev`, `pnpm build`, `pnpm typecheck`.

Adding a shadcn component: `components.json` points shadcn at `src/shared/ui`, `src/shared/lib/utils` and
`src/shared/hooks`. Tailwind stays at 4.3.3 while this PC runs Node 20.18 (4.3.4 and later need Node 20.19 or
newer).
