# frontend

A minimal Next.js frontend (TypeScript, App Router, plain CSS) for trying the backend on your own
computer. It is not the final design.

## Run it

1. Start the backend on port 8000 (see `backend/README.md`, "Manual testing on your PC"), with
   `APP_ENV=development` and `DEV_SIGN_IN=true` in `backend/.env`.
2. From `frontend/`: `pnpm install` once, then `pnpm dev`.
3. Open http://localhost:3000.

The browser calls `/api/...` on the Next.js server, which forwards it to the backend
(`next.config.ts`; change the address with `BACKEND_URL`). So the backend needs no CORS settings.

Sign-in: every call sends the development token `dev`, which the backend accepts only with
`DEV_SIGN_IN=true` (refused in production). Clerk sign-in comes with the real frontend.

If `pnpm` fails with "Cannot find matching keyid", your corepack is too old. Use
`E:\temp\npm-global\pnpm.cmd` (corepack 0.34.7 installed there) or update corepack.

## Pages

| Page | What it does | Needs the database |
|---|---|---|
| `/` | Links and notes | no |
| `/plans` | The plan table, services and tokens from `GET /api/plans` | no |
| `/businesses` | Consent screen, your businesses, New Business form | yes |
| `/businesses/[id]` | One business: its sessions and its facts (confirm or reject) | yes |
| `/sessions/[id]` | Messages, ask the board with live progress, the verdict | yes, and `GROQ_API_KEY` |
| `/usage` | Sessions and quick tasks used and left, fair use today | yes, and Redis |

## Structure

Vertical slices, like the backend: `src/features/<feature>/` holds `api.ts` (calls to the backend),
`types.ts`, `components/` and `index.ts` (the only file other code may import). `src/app/` has thin
pages only. `src/shared/` has code used by two or more features (`lib/api.ts`, `lib/useLoad.ts`,
`lib/format.ts`, `ui/Status.tsx`).

Everything from the backend, including model answers, is shown as text (React escapes it); the
code never uses `dangerouslySetInnerHTML`.

Commands: `pnpm dev`, `pnpm build`, `pnpm typecheck`.
