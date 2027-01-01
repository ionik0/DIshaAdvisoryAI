import { Activity, ClipboardCheck, MessageCircle, Timer } from "lucide-react";
import { showDateTime } from "@/shared/lib/api";
import type { Components, Dashboard } from "../api";

const areas = [
  ["specialists", "Specialists and calculators", "Role selection, structured replies and financial calculations."],
  ["answers", "Question and answer flow", "Boardroom, final answers, and answer validation."],
  ["retrieval", "Knowledge retrieval", "Offline retrieval checks. Live Oracle verification is pending."],
  ["app", "App and admin services", "Selected checks for access, plans, payments and other app services."],
] as const;

const count = new Intl.NumberFormat("en-IN");

function Metric({ icon: Icon, label, value, detail }: {
  icon: typeof Activity; label: string; value: string; detail: string;
}) {
  return <div className="min-w-0 bg-background p-4 sm:p-5">
    <div className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
      <Icon aria-hidden="true" className="size-4 shrink-0 text-emerald-800 dark:text-emerald-300" />{label}
    </div>
    <p className="mt-3 text-2xl font-semibold tabular-nums tracking-tight">{value}</p>
    <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{detail}</p>
  </div>;
}

function Status({ tone, children }: { tone: "good" | "bad" | "quiet"; children: string }) {
  const styles = {
    good: "bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200",
    bad: "bg-red-50 text-red-900 dark:bg-red-950 dark:text-red-200",
    quiet: "bg-secondary text-muted-foreground",
  };
  return <span className={"inline-flex w-fit items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium " + styles[tone]}>
    <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />{children}
  </span>;
}

export function Monitor({ data }: { data: Dashboard }) {
  const report = data.snapshot;
  const offlineRun = data.offline_run;
  const useRun = offlineRun && (!report || Date.parse(offlineRun.generated) >= Date.parse(report.generated));
  const components: Components = (useRun ? offlineRun.components : report?.components) ?? {};
  const checkDate = useRun ? offlineRun.generated : report?.generated;
  const rows = data.days;
  const sessions = rows.reduce((sum, d) => sum + d.answered + d.clarified + d.failed + d.interrupted, 0);
  const failures = rows.reduce((sum, d) => sum + d.failed, 0);
  const elapsed = rows.reduce((sum, d) => sum + d.elapsed_ms, 0);
  const helpful = rows.reduce((sum, d) => sum + d.helpful, 0);
  const wrong = rows.reduce((sum, d) => sum + d.wrong, 0);
  const live = data.monitoring === "available";
  const checked = report?.cases.filter((item) => item.status !== "untested").length ?? 0;
  const passed = report?.cases.filter((item) => item.status === "pass").length ?? 0;
  const needsReview = report?.cases.filter((item) => item.status === "review" || item.status === "fail").length ?? 0;
  const latest = data.live_run;

  return <div className="space-y-6">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold tracking-tight">At a glance</h2>
      <span className="text-xs text-muted-foreground">Activity over the last 7 days · IST</span>
    </div>
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border lg:grid-cols-4">
      <Metric icon={Activity} label="Boardroom sessions" value={live ? count.format(sessions) : "—"}
        detail={live ? count.format(failures) + " failed" : "Monitoring unavailable"} />
      <Metric icon={Timer} label="Average session time" value={live && sessions ? (elapsed / sessions / 1000).toFixed(1) + " s" : "—"}
        detail={live ? "Includes interrupted sessions" : "Requires shared Redis"} />
      <Metric icon={MessageCircle} label="Helpful feedback" value={live && helpful + wrong ? Math.round(100 * helpful / (helpful + wrong)) + "%" : "—"}
        detail={live ? count.format(helpful) + " helpful · " + count.format(wrong) + " wrong" : "Monitoring unavailable"} />
      <Metric icon={ClipboardCheck} label={latest ? "Latest live AI run" : "Saved AI checks"}
        value={latest ? latest.passed + " / " + latest.total : checked ? passed + " / " + checked : "—"}
        detail={latest ? (latest.failed + latest.review) + " flagged · Run " + latest.status
          : checked ? needsReview + " flagged in the published report" : "No saved results published"} />
    </div>
    <section aria-labelledby="coverage-title" className="rounded-xl border bg-background">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-4">
        <h2 id="coverage-title" className="text-lg font-semibold tracking-tight">What’s been checked</h2>
        <span className="text-xs text-muted-foreground">{checkDate ? "Offline report · " + showDateTime(checkDate) : "No offline report available"}</span>
      </div>
      {report?.incomplete && !useRun && <p className="px-5 pt-3 text-sm text-destructive">This report is incomplete. Some suites did not run.</p>}
      <ul className="divide-y">
        {areas.map(([key, title, description]) => {
          const check = components[key];
          const ran = !!(check && check.passed + check.failed);
          return <li key={key} className="grid gap-2 px-5 py-4 sm:grid-cols-[1fr_auto] sm:items-start sm:gap-x-4">
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">{title}</h3>
              <p className="text-xs leading-relaxed text-muted-foreground">{description}</p>
              {!!check?.failed_checks.length && <details className="pt-1 text-xs">
                <summary className="cursor-pointer font-medium">Show failed checks</summary>
                <ul className="mt-2 list-disc space-y-1 break-all pl-4 text-muted-foreground">
                  {check.failed_checks.map((name, index) => <li key={index}>{name}</li>)}
                </ul>
              </details>}
            </div>
            <div className="flex items-center gap-3 sm:justify-end">
              {check && <span className="text-xs tabular-nums text-muted-foreground">
                {count.format(check.passed)} passed · {count.format(check.failed)} failed{check.skipped ? " · " + check.skipped + " skipped" : ""}
              </span>}
              <Status tone={check?.failed ? "bad" : ran && !check.skipped ? "good" : "quiet"}>
                {check?.failed ? "Needs attention" : ran && !check.skipped ? "Offline passed" : ran ? "Partly checked" : "No result"}
              </Status>
            </div>
          </li>;
        })}
      </ul>
    </section>
  </div>;
}
