# Disha standalone evaluations

Reports and responses stay under `evals/`. The offline commands do not start the app or contact
a model. Run from the repository root with the existing backend and KB environments.

## GitHub Actions and the admin report

Run `backend/.venv/Scripts/python.exe -B evals/check.py` on Windows or
`backend/.venv/bin/python -B evals/check.py` on Linux. This runs report and scoring tests,
then selected backend and KB tests. It excludes the eight checks requiring saved responses.
It separately scores any already available responses for the admin summary. Missing responses
are marked untested and do not prevent a passing software run.

The public-repository workflow runs on pushes to dev02 and PRs targeting dev01.
It uses the standard Ubuntu runner, read-only repository permissions and locked dependencies.
The workflow also checks the JSON export, TypeScript and admin build. It neither deploys nor
merges. Branch protection is a separate repository setting. No live models, secrets, Oracle
credentials or heavy retrieval benchmarks are needed. The short-lived artifact contains
only the software counts, revision, timestamp and case IDs, statuses and evidence types.
The run summary shows the software counts even if the admin site is not deployed.

For the admin API, set `EVALUATION_SNAPSHOT` to the absolute path of the generated
`evals/reports/admin.json` or a trusted copy of that file. Refresh reads the file again.
CI does not publish directly into production. A release can package its trusted summary
read-only with the admin API. Never install an unreviewed PR artifact in production.
Use a locally generated report for saved answers since GitHub runners do not receive them.

## 1. Check AI answers

~~~powershell
backend/.venv/Scripts/python.exe -B evals/quality.py
~~~

Open the printed HTML path for the 35 individual prompts and eight boardroom cases.
The JSON alongside it contains outcomes, judge flags and recorded per-call token counts
and elapsed milliseconds where available. Pass `--baseline` with a previous answers JSON
to compare statuses. No saved reply means **untested**. Exit 2 means review or missing
evidence, 1 means at least one failure and 0 means all listed checks passed.

* **Fail** covers invalid output, disallowed roles, unwanted pivots, missing or incorrect
  CFO calculator requests, or a conflicting numeric runway in the board's answer.
* **Review** covers missed concepts, different legitimate role choices, unsupported figures,
  selected guarantee or link patterns, and concerns raised by the optional judge.
* **Pass** means the configured checks found no issues. Phrase checks can miss errors
  and flag valid paraphrases. An unscored judge field means no model judged the reply.
  Read the saved response against the rubric before drawing conclusions about advice.

Cases live in `library.py` and `cases.toml`. Use invented data only. Each record in
`responses/quality/<case-id>.json` contains the case definition and its output. A changed
case requires a fresh sample. Archive existing records before resampling or changing a
prompt or model. The runner checks case changes, not changes to application prompts.

## 2. Optional collection, only after quota approval

Use a confirmed free-only account. The program cannot check provider billing settings.
The live command needs a dedicated environment variable named `DISHA_EVAL_GROQ_KEY`.
Do not put secrets in this directory, command arguments, reports, or chat.

~~~powershell
backend/.venv/Scripts/python.exe -B evals/collect.py cmo-campus --confirm-free-quota --max-calls 1
~~~

This sends one synthetic case to Groq. Run the offline scoring command again to inspect the
new result. No batch mode or automatic resampling. The request cap applies per invocation,
not across days or accounts. It includes failures and any verdict repair. A quota error
stops collection. There is no paid fallback. A failed request can still use quota.

For a separately approved run, `--judge` adds a rubric check using the larger Free model
within the same cap. Allow at least two calls for an executive plus judge. The judge can
be the same model as the Strategist and is not independent ground truth. The board can
need planning, several specialists, a second round and verdict repair. If the cap is too
low a complete answer may not be saved. The hard maximum is seven calls per invocation.

Executives use the backend's prompts, the Strategist uses its planning prompt, and board
cases run the real orchestration with simulated storage and no KB retrieval. Paid roles use
the Free tier as a substitute. No Bedrock behaviour is measured. The only live entry point
is `collect.py`. Test its paths with fake models and blocked external sockets using
`backend/.venv/Scripts/python.exe -B evals/test_quality_checks.py`.

## 3. Measure retrieval with local models

~~~powershell
python -B evals/retrieval.py
~~~

Requires both existing ONNX models under `kb/models/` and the KB virtual environment.
This runs the unchanged `kb/scripts/eval_offline.py` on the CPU. The first progress line
appears after embedding the content and processing nine questions. It can take a while.
No downloads, credentials, Groq calls or Oracle connection are required.
The report uses the KB's own decision for English and Hinglish. Both groups share the
same off-topic questions. Exit 0 means pass, 1 means fail and 2 means incomplete.
Use `--from-log` with a full UTF-8 console log to regenerate the reports without rerunning
the models. Partial runs cannot produce a passing report.

## 4. Run the software checks

Run from the repository root using Python 3.11+ and the existing backend and KB virtual environments.

~~~powershell
python -B evals/run.py
~~~

Open the timestamped HTML file printed at the end. The matching JSON file records check IDs
and outcomes. To compare against an earlier run, pass its JSON file to
`python -B evals/run.py --baseline evals/reports/<filename>.json`.
The comparison lists added, removed and changed checks. Review changes manually.
Run `python -B evals/test_report.py` to test the report logic.

* Exit 0 means every selected check passed.
* Exit 1 means a check failed. See the terminal for pytest diagnostics.
* Exit 2 means incomplete coverage, including missing saved answers or unavailable environments.
  A failure takes precedence over incomplete coverage.

### What runs

The runner calls selected existing pytest suites in separate processes and runs eight new
synthetic cases through the backend boardroom service. The Strategist and executive replies
are queued in advance. Checks cover allowed roles, prompt routing, discussion rounds,
the calculator handoff and the final verdict event. The KB checks cover content, ranking logic,
answer validation and scoring with test doubles. No live eval scripts are run.

The runner uses a filtered environment, disables pytest caching and Python bytecode writes,
and blocks external Python socket connections in its workers. Windows asyncio needs loopback.
No server, provider credentials, paid API, admin changes or real founder records are needed.
Reports and response files stay local and are ignored by Git.

### Legacy saved board answers

For a question from `cases.toml`, a saved board result for the same synthetic business can be
placed in `evals/responses/<case-id>.json`. Use only synthetic data. For example, the shape
for `cash-runway.json` is shown below. A hand-written example tests the checker only.

~~~json
{
  "agents": ["cfo"],
  "verdict": {
    "verdict": "viable_with_conditions",
    "answer": "Cash lasts 5 months.",
    "confidence": "medium"
  }
}
~~~

Versioned quality records take precedence. Missing files are untested. Legacy answers in the
software checks are checked against the scenario's exact expected
executive list, the backend verdict parser, number checks against the question and reference
result, and the no-unrequested-pivots rule. The runway check expects a numeric English month
count. These narrow checks can flag reasonable alternative answers for review. They do not
measure general advice quality, prove factual accuracy, or verify a file's model of origin.
No live inference, embedding search, browser testing or production monitoring is included.
