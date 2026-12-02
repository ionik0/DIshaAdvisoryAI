# Contributing

Both of us use Claude Code. `CLAUDE.md` and `docs/` are the shared context: Claude reads `CLAUDE.md`
automatically, and it links the rest.

## Getting started

```bash
git clone https://github.com/ionik0/DIshaAdvisoryAI.git
cd DIshaAdvisoryAI
git checkout dev01
```

Then open the folder in Claude Code. Put personal notes in `CLAUDE.local.md` and personal Claude settings in
`.claude/settings.local.json`; both are gitignored.

Local setup commands for frontend and backend will be added here once they are scaffolded.

## Branches

- `main`: stable. Only updated from `dev01` by a reviewed PR.
- `dev01`: integration branch.
- Work branches off `dev01`: `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`, `infra/<short-name>`.
- PRs go into `dev01`. The other person reviews before merge.

## Commits

- Small and focused. Imperative subject under ~70 chars, e.g. `Add session routing cache`.
- Never commit `.env*`, keys, Oracle wallets or dumps.

## Pull requests

- Say what changed and why, and how you checked it.
- If the change alters architecture, data model, agent flow or screens, update the matching file in `docs/`
  in the same PR, and add an entry to `docs/DECISIONS.md` for deliberate choices.
- New dependencies are called out explicitly in the PR description.

## Working with Claude Code

- Ask Claude to discuss the approach first for anything non-trivial; it is instructed to wait for a go-ahead.
- Claude will ask before installing packages, committing or pushing.
- If Claude gets something wrong because the docs were missing or unclear, fix the docs, not just the code.
