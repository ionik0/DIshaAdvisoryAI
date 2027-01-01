"use client";

import { useCallback, useEffect, useState } from "react";
import { Play, Square } from "lucide-react";
import { apiGet, apiPost, errorText } from "@/shared/lib/api";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Muted } from "@/shared/ui/Status";
import { modes, scores, type Decision, type History, type Mode, type Row } from "../run-comparison";
import { caseLabel, NeedsAttention, RunComparison, runLabel, runsEndpoint as endpoint } from "./RunInsights";

type Evidence = {
  question: string; rubric: string; notes: string[]; answer: unknown; error?: string;
  usage: { model: string; input_tokens?: number; output_tokens?: number; ms?: number }[];
};
type Detail = Row & { detail: Evidence; note?: string; previous?: { status: string; detail: Evidence } };

function AnswerReview({ url, row, saved }: { url: string; row: Row; saved: () => void }) {
  const [result, setResult] = useState<Detail>();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    let current = true;
    void apiGet<Detail>(url).then((data) => {
      if (current) {
        setResult(data);
        setNote(data.note ?? "");
      }
    }).catch((err) => { if (current) setError(errorText(err)); });
    return () => { current = false; };
  }, [url]);
  async function review(decision: Decision) {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await apiPost(url, { decision, note });
      setMessage(decision === "accepted" ? "Saved as acceptable." : "Saved as needs fixing.");
      saved();
    } catch (err) { setError(errorText(err)); }
    finally { setSaving(false); }
  }
  return <article className="space-y-4 border bg-background p-4" aria-label="Answer review">
    <div className="flex flex-wrap justify-between gap-2">
      <h3 className="font-bold">{row.case_id.replaceAll("-", " ").replaceAll("_", " ")}</h3>
      <span className="text-sm">Automatic check · {scores[row.status]}</span>
    </div>
    {error && <ErrorLine text={error} />}
    {!result ? <Muted>Loading answer details…</Muted> : <>
      <div className="grid gap-4 md:grid-cols-2">
        <div><h4 className="font-semibold">Question</h4><p className="text-sm">{result.detail.question}</p></div>
        <div><h4 className="font-semibold">What a good answer should do</h4><p className="text-sm">{result.detail.rubric}</p></div>
      </div>
      <div><h4 className="font-semibold">Actual answer</h4>
        <AnswerText answer={result.detail.answer} empty={result.detail.error} /></div>
      {result.detail.notes.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm">{result.detail.notes.map((note, i) => <li key={i}>{note}</li>)}</ul>}
      {result.detail.usage.length > 0 && <Muted>{result.detail.usage.length} model calls · {result.detail.usage.reduce((sum, call) => sum + (call.input_tokens ?? 0) + (call.output_tokens ?? 0), 0).toLocaleString()} tokens · {(result.detail.usage.reduce((sum, call) => sum + (call.ms ?? 0), 0) / 1000).toFixed(1)} s across calls</Muted>}
      {result.detail.usage.length > 0 && <Muted>Models used · {[...new Set(result.detail.usage.map((call) => call.model))].join(", ")}</Muted>}
      {result.previous && <details className="border p-3"><summary className="cursor-pointer text-sm font-medium">Previous answer · {scores[result.previous.status]}</summary>
        <AnswerText answer={result.previous.detail.answer} empty={result.previous.detail.error} /></details>}
      <label className="block text-sm font-medium">Review note
        <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000}
          rows={3} className="mt-1 w-full rounded-md border bg-background p-2" />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button disabled={saving} variant="outline" onClick={() => void review("accepted")}>Accept answer</Button>
        <Button disabled={saving} variant="outline" onClick={() => void review("needs_fix")}>Flag for a fix</Button>
      </div>
      <p role="status" className="text-sm">{message}</p>
    </>}
  </article>;
}

function AnswerText({ answer, empty }: { answer: unknown; empty?: string }) {
  if (!answer || typeof answer !== "object") return <Muted>{empty ?? "No saved answer."}</Muted>;
  const item = answer as Record<string, unknown>;
  const verdict = item.verdict;
  const content = verdict && typeof verdict === "object" ? verdict as Record<string, unknown> : item;
  const main = content.answer ?? content.summary ?? content.clarifying_question;
  const points = content.next_steps ?? content.points;
  return <div className="mt-2 space-y-2 rounded-md bg-secondary p-3 text-sm">
    {typeof main === "string" && <p>{main}</p>}
    {Array.isArray(points) && <ul className="list-disc space-y-1 pl-5">
      {points.filter((point): point is string => typeof point === "string")
        .map((point, index) => <li key={index}>{point}</li>)}
    </ul>}
    {Array.isArray(item.executives) && <p>Selected roles · {item.executives.join(", ") || "None"}</p>}
    <details><summary className="cursor-pointer font-medium">Full answer data</summary>
      <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs">{JSON.stringify(answer, null, 2)}</pre>
    </details>
  </div>;
}

export function RunControls({ view, openReview }: { view: string; openReview: () => void }) {
  const [history, setHistory] = useState<History>();
  const [mode, setMode] = useState<Mode>("offline");
  const [confirm, setConfirm] = useState(false);
  const [runId, setRunId] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [caseId, setCaseId] = useState("");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const active = history?.runs.find((run) => run.status === "running");
  const selected = history?.runs.find((run) => run.id === runId) ?? history?.runs[0];
  const selectedId = selected?.id;
  const liveMode = mode === "all" || mode === "review";
  const selectedCase = rows.find((row) => row.case_id === caseId);
  const reload = useCallback(async () => {
    setHistory(await apiGet<History>(endpoint));
  }, []);
  const loadCases = useCallback(async (id: string) => {
    setRows(await apiGet<Row[]>(endpoint + "/" + id));
  }, []);
  useEffect(() => {
    void reload().catch((err) => setError(errorText(err)));
  }, [reload]);
  useEffect(() => {
    let current = true;
    if (selectedId) void apiGet<Row[]>(endpoint + "/" + selectedId).then((data) => {
      if (current) setRows(data);
    }).catch((err) => { if (current) setError(errorText(err)); });
    return () => { current = false; };
  }, [selectedId, selected?.complete]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      void reload().catch((err) => setError(errorText(err)));
    }, active ? 2000 : 15000);
    return () => window.clearInterval(timer);
  }, [active, reload]);
  async function act(path: string, body: object, select = false) {
    setWorking(true);
    setError("");
    try {
      const response = await apiPost<{ id?: string }>(endpoint + path, body);
      if (select && response.id) {
        setRunId(response.id);
        setCaseId("");
        setRows([]);
        setConfirm(false);
      }
      await reload();
    } catch (err) { setError(errorText(err)); }
    finally { setWorking(false); }
  }
  const canResume = selected && ["stopped", "failed", "interrupted"].includes(selected.status)
    && (selected.mode === "all" || selected.mode === "review");
  function openRun(id: string, answerId = "") {
    if (id !== selectedId) setRows([]);
    setRunId(id);
    setCaseId(answerId);
    setConfirm(false);
    openReview();
  }
  if (view === "Overview") {
    return history?.enabled ? <NeedsAttention history={history} open={openRun} />
      : error ? <ErrorLine text={error} /> : null;
  }
  if (view !== "Run and review") return null;
  return <section aria-label="Evaluation runs" className="space-y-5 rounded-lg border bg-secondary/30 p-5">
    <div className="space-y-1">
      <h2 className="text-xl font-bold">Run and review evaluations</h2>
      <Muted>Choose what to check. Open an answer below to accept it or flag it for a fix.</Muted>
    </div>
    {error && <ErrorLine text={error} />}
    {history && !history.enabled && <Muted>Runs and answer review require one-time setup.</Muted>}
    {history?.enabled && <>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm font-medium">Run type
          <select className="h-9 rounded-md border bg-background px-2" value={mode}
            onChange={(e) => { setMode(e.target.value as Mode); setConfirm(false); }}>
            {Object.entries(modes).filter(([key]) => key !== "saved").map(([key, label]) =>
              <option key={key} value={key} disabled={!history.live && (key === "all" || key === "review")}>{label}</option>)}
          </select>
        </label>
        <Button disabled={working || !!active || (liveMode && !confirm)}
          onClick={() => void act("", { mode, confirm_free_quota: confirm }, true)}><Play />Run evaluations</Button>
        {active && <Button variant="outline" disabled={working || !!active.stop}
          onClick={() => void act("/" + active.id + "/stop", {})}><Square />{active.stop ? "Stop requested" : "Stop after current case"}</Button>}
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer font-medium text-muted-foreground">More options</summary>
        <Button className="mt-2" size="sm" variant="outline" disabled={working || !!active}
          onClick={() => void act("", { mode: "saved" }, true)}>Import saved answers</Button>
      </details>
      {!history.live && <Muted>Live AI checks are off. You can still check the software and review saved answers.</Muted>}
      {(liveMode || canResume) && <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} className="mt-1" />
        Use the shared free AI quota. The run pauses if quota is low.
      </label>}
      {selected && <>
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm font-medium">Run history
            <select className="h-9 max-w-full rounded-md border bg-background px-2" value={selected.id}
              onChange={(e) => openRun(e.target.value)}>
              {history.runs.map((run) => <option key={run.id} value={run.id}>
                {runLabel(run)} · {run.status}
              </option>)}
            </select>
          </label>
          {canResume && <Button variant="outline" disabled={working || !!active || !confirm || !history.live}
            onClick={() => void act("", { mode: selected.mode, resume: selected.id, confirm_free_quota: confirm }, true)}>Resume remaining cases</Button>}
        </div>
        <p role="status" className="text-sm capitalize">{selected.status}{selected.total > 0 && " · " + selected.complete + " of " + selected.total + " cases"}</p>
        {selected.summary?.version && <Muted>Test version · {selected.summary.version}</Muted>}
        {selected.status === "running" && <progress className="w-full" aria-label="Evaluation progress"
          max={selected.total || undefined} value={selected.total ? selected.complete : undefined} />}
        {selected.summary?.message && <Muted>{selected.summary.message}</Muted>}
        {selected.summary?.checks && <Muted>{selected.summary.checks.pass} checks passed · {selected.summary.checks.fail} failed · {selected.summary.checks.untested} skipped</Muted>}
        <RunComparison key={selected.id} run={selected} history={history.runs} rows={rows} openAnswer={setCaseId} />
        {rows.length > 0 && <label className="grid gap-1 text-sm font-medium">Review an answer
          <select className="h-9 rounded-md border bg-background px-2" value={caseId}
            onChange={(e) => setCaseId(e.target.value)}>
            <option value="">Choose a case</option>
            {rows.map((row) => <option key={row.case_id} value={row.case_id}>
              {caseLabel(row.case_id)} · {scores[row.status]}{row.decision ? row.decision === "accepted" ? " · Acceptable" : " · Needs fixing" : ""}
            </option>)}
          </select>
        </label>}
        {selectedCase && <AnswerReview key={selected.id + caseId} row={selectedCase}
          url={endpoint + "/" + selected.id + "/cases/" + caseId}
          saved={() => { void Promise.all([loadCases(selected.id), reload()]).catch((err) => setError(errorText(err))); }} />}
      </>}
    </>}
  </section>;
}
