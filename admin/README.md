# admin

The admin dashboard website, for the Disha team only. **Folders only for now: nothing is built yet**
(docs/ANSWERS.md, row 79). The founder-facing app in `frontend/` comes first.

```
admin/src/
  app/                  pages (thin, like frontend/)
  features/
    auth/               admin sign-in
    overview/           founders, businesses, sessions, today's AI spending
    founders/           list of founders
    usage/              tokens and cost per day and model
    deletions/          what is waiting in the 30 days, with Restore
    activity/           which admin did what, and when
  shared/lib, shared/ui code used by two or more features
```

Rules for when it is built:
- It is a separate Vercel project, and it never connects to the database. It only calls the backend.
- A private URL is not protection. The backend checks on every admin request that the signed-in
  person is on the admin list.
- Planned: the admin endpoints run as their own backend app, from the same codebase, with a limited
  database login.
