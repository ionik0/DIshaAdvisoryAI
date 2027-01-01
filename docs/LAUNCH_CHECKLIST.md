# Disha AI launch checks

Use this checklist for the evaluation and knowledge base work on `dev02`.

## When the changes are ready for review

- [ ] Open a PR into `dev01`. Check the push and PR workflows, then get a teammate's review.
- [ ] Confirm a fresh run of all 43 AI cases on the release version and intended launch model.
  Use approved free quota for free models and review the flagged cases. Record the version,
  model, results, and any unresolved failures in the release notes.

## When the admin app is deployed

- [ ] Set up admin access, persistent evaluation history, the published report, shared Redis,
  and the confirmed free-only Groq key. Ask the lead to sign in, run a check, and save a review.
- [ ] Use a test session to confirm the shared trace ID appears in the deployed backend and
  KB logs. Confirm the expected activity appears in the admin panel.

## When Oracle and the KB server are ready

- [ ] Verify live retrieval, citations, no-result handling, content refresh, and private
  document access using test businesses.
- [ ] Check backup restore and alerts with the KB server owner.

The [admin setup guide](../admin/README.md#run-and-review-evaluations) and the
[KB server checklist](../kb/CLAUDE.md#security-checklist-for-the-kb-server-slice-7e-root-rule-33)
cover the host setup.
