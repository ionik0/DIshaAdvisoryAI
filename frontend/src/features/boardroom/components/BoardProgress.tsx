// The board at work: a thin line for how far the session has got, then one row for the
// Strategist and one for each executive it picked, with what each is doing now. Built only from
// the events the backend streams (status, agent_started, agent_done, verdict).

import { agentName } from "@/shared/lib/format";

export type AgentState = "working" | "done" | "failed";

// The order of the backend's steps; "agents" is the first round, "done" means the verdict came.
// "clarify" (the Strategist asked the founder something) is not in the list: the line stays short.
const STEP_ORDER = ["reading", "planning", "searching", "agents", "discussing", "writing", "done"];

const STEP_TEXT: Record<string, string> = {
  reading: "Reading your business and earlier answers",
  planning: "Planning who should answer",
  searching: "Searching Disha's knowledge base",
  agents: "The board is analysing your question",
  discussing: "The board is discussing what each found",
  writing: "Writing one answer",
  done: "Answer ready",
  clarify: "The Strategist needs to know more before the board starts",
};

// Steps after which the stream ends normally, so the rows are not shown as stopped.
const FINAL_STEPS = new Set(["done", "clarify"]);

type Props = {
  step: string;
  agents: Record<string, AgentState>; // by role, in the order they started
  running: boolean; // false once the stream has ended, for any reason
};

export function BoardProgress({ step, agents, running }: Props) {
  const stepIndex = Math.max(STEP_ORDER.indexOf(step), 0);
  const percent = Math.round(((stepIndex + 1) / STEP_ORDER.length) * 100);
  const discussing = stepIndex >= STEP_ORDER.indexOf("discussing");

  return (
    <section className="fade-in my-10" aria-label="The board at work">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="m-0!">The board</h3>
        <p className="text-sm" aria-live="polite">
          {running || FINAL_STEPS.has(step) ? STEP_TEXT[step] ?? step : "Stopped"}
        </p>
      </div>
      <div className="mt-3 h-0.5 bg-border" aria-hidden="true">
        <div className="h-full bg-foreground transition-[width] duration-500" style={{ width: `${percent}%` }} />
      </div>
      <ol className="mt-2 list-none pl-0! text-sm">
        <Row who="Strategist" {...strategistRow(step, running)} />
        {Object.entries(agents).map(([role, state]) => (
          <Row key={role} who={agentName(role)} {...agentRow(state, discussing, running)} />
        ))}
      </ol>
    </section>
  );
}

export type RowLook = { text: string; mark: "working" | "done" | "failed" | "stopped" };

// Also used by the board's mascots (BoardParty), so both always agree.
export function strategistRow(step: string, running: boolean): RowLook {
  if (step === "done") return { text: "Wrote the answer", mark: "done" };
  if (step === "clarify") return { text: "Asked you a question", mark: "done" };
  if (!running) return { text: "Stopped", mark: "stopped" };
  if (step === "reading" || step === "planning") return { text: "Planning the session", mark: "working" };
  if (step === "writing") return { text: "Writing the answer", mark: "working" };
  return { text: "Planned the session", mark: "done" };
}

export function agentRow(state: AgentState, discussing: boolean, running: boolean): RowLook {
  if (state === "failed") return { text: "Could not answer", mark: "failed" };
  if (state === "done") return { text: discussing ? "Finished the discussion" : "Finished", mark: "done" };
  if (!running) return { text: "Stopped", mark: "stopped" };
  return { text: discussing ? "Discussing" : "Analysing", mark: "working" };
}

function Row({ who, text, mark }: { who: string } & RowLook) {
  return (
    <li className="mt-0! grid grid-cols-[minmax(0,4fr)_minmax(0,7fr)_1.5rem] items-center gap-4 border-b py-3">
      <span className="font-medium">{who}</span>
      <span className={mark === "failed" ? "text-signal" : "text-muted-foreground"}>{text}</span>
      <span className="flex justify-end" aria-hidden="true">
        {mark === "working" && <span className="working-dot" />}
        {mark === "done" && "✓"}
        {mark === "failed" && <span className="text-signal">×</span>}
        {mark === "stopped" && <span className="text-muted-foreground">–</span>}
      </span>
    </li>
  );
}
