"use client";

import { Activity as ActivityIcon, ClipboardList, Download, LayoutDashboard, RefreshCw } from "lucide-react";
import { useState } from "react";

import { showDateTime } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Button } from "@/shared/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { getEvaluations, type Dashboard, type Day, type Snapshot } from "../api";
import { exportSummary } from "../export";
import { RunControls } from "./RunControls";
import { Monitor } from "./Monitor";

const labels = { pass: "Passed", fail: "Failed", review: "Review", untested: "Untested" };
const states = ["pass", "fail", "review", "untested"] as const;
const fmt = new Intl.NumberFormat("en-IN");

function Metric({ label, count }: { label: string; count: number }) {
  return (
    <div className="border-t-2 border-foreground pt-3">
      <div className="text-3xl font-bold tabular-nums">{fmt.format(count)}</div>
      <Muted>{label}</Muted>
    </div>
  );
}

function Cases({ report }: { report: Snapshot }) {
  const [filter, setFilter] = useState("all");
  const [role, setRole] = useState("all");
  const roles = [...new Set(report.cases.map((c) => c.id.split("-")[0]))].sort();
  const visible = report.cases.filter((c) =>
    (filter === "all" || c.status === filter) && (role === "all" || c.id.startsWith(role + "-")));
  const tested = report.cases.filter((c) => c.status !== "untested").length;
  return (
    <section className="space-y-5">
      <h2 className="text-xl font-bold">Saved answer checks</h2>
      <Muted>{tested} of {report.cases.length} cases have results. These checks use saved responses. Refreshing never calls a model.</Muted>
      <div className="flex flex-wrap items-center gap-2">
        {(["all", ...states] as const).map((state) => (
          <Button key={state} variant={filter === state ? "default" : "outline"} size="sm"
            aria-pressed={filter === state} onClick={() => setFilter(state)}>
            {state === "all" ? "All" : labels[state]} ({report.cases.filter((c) => state === "all" || c.status === state).length})
          </Button>
        ))}
        <select className="h-9 border border-foreground bg-background px-2 text-sm sm:ml-auto"
          aria-label="Board member" value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="all">All board members</option>
          {roles.map((name) => <option key={name} value={name}>{name.replaceAll("_", " ").toUpperCase()}</option>)}
        </select>
      </div>
      <div className="max-h-80 overflow-y-auto">
        <Table>
          <TableHeader><TableRow>{["Scenario", "Evidence", "Result"].map((title) =>
            <TableHead key={title}>{title}</TableHead>)}</TableRow></TableHeader>
          <TableBody>{visible.map((c) => (
            <TableRow key={c.id}>
              <TableCell>{c.id.replaceAll("-", " · ").replaceAll("_", " ")}</TableCell>
              <TableCell>{c.source === "missing" ? "No saved answer" : c.source}</TableCell>
              <TableCell className={c.status === "fail" ? "text-destructive font-bold" : "font-medium"}>
                {labels[c.status]}
              </TableCell>
            </TableRow>
          ))}</TableBody>
        </Table>
        {!visible.length && <Muted>No scenarios match these filters.</Muted>}
      </div>
    </section>
  );
}

function sessions(d: Day) {
  return d.answered + d.failed + d.interrupted + d.clarified;
}

function Activity({ data }: { data: Dashboard }) {
  const [today, setToday] = useState(false);
  const rows = today ? data.days.slice(0, 1) : data.days;
  const failures = rows.reduce((total, day) => total + day.failed, 0);
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-bold">Boardroom activity</h2>
        {data.monitoring === "available" && <div className="flex gap-2">
          {[true, false].map((one) => <Button key={String(one)} size="sm" aria-pressed={today === one}
            variant={today === one ? "default" : "outline"} onClick={() => setToday(one)}>
            {one ? "Today" : "7 days"}
          </Button>)}
        </div>}
      </div>
      {data.monitoring === "unconfigured" ? <Muted>Monitoring needs a shared Redis connection.</Muted>
        : data.monitoring === "unavailable" ? <ErrorLine text="Monitoring is unavailable. Refresh to try again." />
        : !rows.some((d) => sessions(d) || d.helpful || d.wrong) ? <Muted>No boardroom activity recorded for this period.</Muted>
        : <>
          {failures > 0 && <ErrorLine text={fmt.format(failures) + (failures === 1 ? " failed session" : " failed sessions") + " in this period."} />}
          <div className="overflow-x-auto"><Table>
            <TableHeader><TableRow>{["Date (IST)", "Answered", "Clarified", "Failed", "Interrupted", "Busy", "Model calls", "Tokens", "Avg. time"].map((label) =>
              <TableHead key={label}>{label}</TableHead>)}</TableRow></TableHeader>
            <TableBody>{rows.map((d) => <TableRow key={d.day} className="tabular-nums">
              <TableCell>{d.day}</TableCell>
              {[d.answered, d.clarified, d.failed, d.interrupted, d.busy, d.calls, d.tokens].map((value, i) =>
                <TableCell key={i}>{fmt.format(value)}</TableCell>)}
              <TableCell>{sessions(d) ? (d.elapsed_ms / sessions(d) / 1000).toFixed(1) + " s" : "—"}</TableCell>
            </TableRow>)}</TableBody>
          </Table></div>
          <Muted>Busy is counted within session outcomes. Calls and tokens count model replies. Time includes interrupted sessions.</Muted>
          <div className="bg-secondary p-4">
            <h3 className="font-bold">Founder feedback</h3>
            <p className="my-1 tabular-nums">
              {fmt.format(rows.reduce((n, d) => n + d.helpful, 0))} Helpful · {fmt.format(rows.reduce((n, d) => n + d.wrong, 0))} Wrong
            </p>
            <Muted>Counts feedback submissions, including changes to an earlier rating.</Muted>
          </div>
        </>}
    </section>
  );
}

export function Evaluations() {
  const { data, loading, error, reload } = useLoad("evaluations", getEvaluations);
  const [view, setView] = useState("Overview");
  const report = data?.snapshot;
  const views = [
    ["Overview", LayoutDashboard],
    ["Run and review", ClipboardList],
    ["Activity and reports", ActivityIcon],
  ] as const;
  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 pb-8">
      <header className="rounded-xl border border-emerald-100 bg-emerald-50/70 p-5 dark:border-emerald-900 dark:bg-emerald-950/30 sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-5">
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-emerald-900 dark:text-emerald-200">
              <ActivityIcon aria-hidden="true" className="size-4" />Disha AI monitoring
            </div>
            <h1 className="text-3xl font-semibold tracking-tight">AI evaluations</h1>
            <p className="max-w-md text-sm leading-relaxed text-muted-foreground">Check how Disha is performing, review flagged answers, and see which features have been verified.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className="rounded-md bg-background" disabled={loading} onClick={reload}><RefreshCw />Refresh</Button>
            {view === "Activity and reports" && <Button variant="outline" className="rounded-md bg-background"
              disabled={!data || loading || !!error} onClick={() => data && exportSummary(data)}>
              <Download />Download JSON
            </Button>}
          </div>
        </div>
      </header>
      <div role="group" aria-label="Evaluation views" className="flex flex-wrap gap-2 border-b pb-3">
        {views.map(([label, Icon]) => (
          <Button key={label} size="sm" variant="ghost" aria-pressed={view === label}
            className={view === label ? "rounded-md bg-secondary font-semibold" : "rounded-md text-muted-foreground"}
            onClick={() => setView(label)}><Icon aria-hidden="true" />{label}</Button>
        ))}
      </div>
      <RunControls view={view} openReview={() => setView("Run and review")} />
      {view !== "Run and review" && (error ? <ErrorLine text={error} /> : !data ? <Loading /> :
        view === "Overview" ? <Monitor data={data} /> : <div className="space-y-8">
        {report ? <section className="space-y-4">
          <h2 className="text-xl font-bold">Offline software checks</h2>
          <Muted>Report from {showDateTime(report.generated)} · {report.revision.slice(0, 10)}</Muted>
          {report.incomplete && <ErrorLine text="This report is incomplete. Some suites did not run." />}
          <div className="grid grid-cols-3 gap-4">
            <Metric label="Passed" count={report.passed} />
            <Metric label="Failed" count={report.failed} />
            <Metric label="Skipped" count={report.skipped} />
          </div>
        </section> : data.report_state === "invalid" ? <ErrorLine text="The evaluation report could not be read." />
          : <Muted>No evaluation report has been published yet.</Muted>}
        <Activity data={data} />
        {report && <Cases report={report} />}
        <Muted>Last refreshed {showDateTime(data.checked)}</Muted>
      </div>)}
    </div>
  );
}
