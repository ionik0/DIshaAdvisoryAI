"use client";

import { useEffect, useState } from "react";
import { apiGet, errorText, showDateTime } from "@/shared/lib/api";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Muted } from "@/shared/ui/Status";
import { compareAnswers, modes, scores, type History, type Row, type Run } from "../run-comparison";

export const runsEndpoint = "/api/admin/evaluations/runs";

export function runLabel(run: Run) {
  return modes[run.mode] + " · " + showDateTime(new Date(run.created * 1000).toISOString());
}

export function caseLabel(id: string) {
  return id.replaceAll("-", " ").replaceAll("_", " ");
}

export function NeedsAttention({ history, open }: {
  history: History; open: (runId: string, caseId?: string) => void;
}) {
  const byMode = new Map<string, Run>();
  for (const run of history.runs) {
    const group = run.mode === "review" || run.mode === "all" ? "ai" : run.mode;
    if (!byMode.has(group)) byMode.set(group, run);
  }
  const runs = [...byMode.values()].filter((run) => ["failed", "stopped", "interrupted"].includes(run.status));
  const flags = history.attention;
  return <section aria-labelledby="attention-title" className="space-y-3 rounded-xl border bg-background p-4 sm:p-5">
    <h2 id="attention-title" className="text-lg font-semibold tracking-tight">Needs attention</h2>
    {!runs.length && !flags.length && <Muted>No open flags in recent runs.</Muted>}
    {!!runs.length && <ul className="divide-y">{runs.map((run) => <li key={run.id}
      className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
      <span>{modes[run.mode]} · {run.status === "stopped" ? "Paused" : run.status === "failed" ? "Failed" : "Interrupted"}</span>
      <Button size="sm" variant="outline" onClick={() => open(run.id)}>View run</Button>
    </li>)}</ul>}
    {!!flags.length && <>
      <ul className="divide-y">{flags.slice(0, 4).map((flag) => <li key={flag.case_id}
        className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
        <span><span className="font-medium capitalize">{caseLabel(flag.case_id)}</span>{" · "}
          {flag.decision === "needs_fix" ? "Flagged for a fix" : scores[flag.status]}</span>
        <Button size="sm" variant="outline" onClick={() => open(flag.run, flag.case_id)}>Review answer</Button>
      </li>)}</ul>
      {flags.length > 4 && <details className="text-sm"><summary className="cursor-pointer font-medium">See {flags.length - 4} more flags</summary>
        <ul className="mt-2 divide-y">{flags.slice(4).map((flag) => <li key={flag.case_id}
          className="flex flex-wrap items-center justify-between gap-2 py-2">
          <span className="capitalize">{caseLabel(flag.case_id)}</span>
          <Button size="sm" variant="outline" onClick={() => open(flag.run, flag.case_id)}>Review answer</Button>
        </li>)}</ul>
      </details>}
    </>}
  </section>;
}

export function RunComparison({ run, history, rows, openAnswer }: {
  run: Run; history: Run[]; rows: Row[]; openAnswer: (caseId: string) => void;
}) {
  const [baselineId, setBaseline] = useState("");
  const [evidence, setEvidence] = useState<{ id: string; rows: Row[] }>();
  const [error, setError] = useState("");
  const choices = history.filter((item) => item.id !== run.id && item.status !== "running" && item.complete > 0);
  const baseline = choices.find((item) => item.id === baselineId);
  useEffect(() => {
    if (!baselineId) return;
    let current = true;
    void apiGet<Row[]>(runsEndpoint + "/" + baselineId)
      .then((data) => { if (current) setEvidence({ id: baselineId, rows: data }); })
      .catch((err) => { if (current) setError(errorText(err)); });
    return () => { current = false; };
  }, [baselineId]);
  if (!choices.length || run.status === "running" || !run.complete) return null;
  const result = baseline && evidence?.id === baseline.id ? compareAnswers(rows, evidence.rows) : null;
  return <details className="rounded-md border bg-background p-3">
    <summary className="cursor-pointer text-sm font-semibold">Compare runs</summary>
    <div className="mt-3 space-y-3">
      <label className="grid gap-1 text-sm font-medium">Compare with
        <select className="h-9 w-full min-w-0 rounded-md border bg-background px-2"
          value={baselineId} onChange={(e) => { setBaseline(e.target.value); setError(""); }}>
          <option value="">Choose a run</option>
          {choices.map((item) => <option key={item.id} value={item.id}>{runLabel(item)}</option>)}
        </select>
      </label>
      {error && <ErrorLine text={error} />}
      {baseline && !error && !result && <Muted>Loading comparison…</Muted>}
      {result && <>
        <p role="status" className="text-sm font-medium">{result.changes.filter((c) => c.improved).length} improved · {result.changes.filter((c) => !c.improved).length} worsened · {result.unchanged} unchanged</p>
        {result.excluded > 0 && <Muted>{result.excluded} cases could not be compared because they changed or lacked a result in one run.</Muted>}
        <Muted>Based on automatic scores. Saved runs can contain answers collected earlier.</Muted>
        <ul className="divide-y">{result.changes.map((change) => <li key={change.caseId}
          className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
          <span><span className="font-medium capitalize">{caseLabel(change.caseId)}</span>{" · "}{scores[change.before]} → {scores[change.after]}</span>
          <Button variant="outline" size="sm" onClick={() => openAnswer(change.caseId)}>Open answer</Button>
        </li>)}</ul>
        {run.summary?.checks && baseline?.summary?.checks && <Muted>
          Software checks failed · {baseline.summary.checks.fail} in the comparison run, {run.summary.checks.fail} in the selected run.
        </Muted>}
        <Muted>Test version · {baseline?.summary?.version ?? "Unavailable"} → {run.summary?.version ?? "Unavailable"}</Muted>
      </>}
    </div>
  </details>;
}
