"use client";

// The board's one consolidated answer with its verdict, in the Swiss layout: the verdict word
// and its meter, the answer, the numbers worked out by code, the conditions, then the rest in
// tabs so the page stays short. Text only (React escapes it), so nothing in the model's answer
// can run as HTML (CLAUDE.md rule 30).

import { type ReactNode, useId, useState } from "react";

import { agentName } from "@/shared/lib/format";

import { calcLabel, calcValue } from "../numbers";
import type { AnswerView, Calculation, VerdictKind, VerdictShown } from "../types";

const VERDICT_TEXT: Record<VerdictKind, string> = {
  viable: "Viable",
  viable_with_conditions: "Viable with conditions",
  not_viable: "Not viable",
};

// Filled squares out of three, so the verdict reads without relying on colour.
const VERDICT_SQUARES: Record<VerdictKind, number> = {
  viable: 3,
  viable_with_conditions: 2,
  not_viable: 1,
};

type Props = {
  event: AnswerView; // a live verdict, or an earlier answer of the session
  feedback?: ReactNode; // the Helpful, Wrong, Copy and Make a branch buttons for this answer
  when?: string; // for an earlier answer: when it was given
};

export function VerdictView({ event, feedback, when }: Props) {
  const v = event.verdict;
  const notViable = v.verdict === "not_viable";
  const board = ["Strategist", ...event.agents.map(agentName)].join(", ");

  return (
    <section className="fade-in my-12 border-t-2 border-rule pt-6" aria-label="Verdict">
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
        <div className="min-w-0">
          <p className="eyebrow">{when ? `Verdict, ${when}` : "Verdict"}</p>
          <h2 className={`mt-2 mb-0 text-4xl md:text-6xl ${notViable ? "text-signal" : ""}`}>
            {VERDICT_TEXT[v.verdict]}
          </h2>
        </div>
        <div className="text-sm md:text-right">
          <Meter kind={v.verdict} />
          <p className="mt-2 text-muted-foreground">Confidence: {v.confidence}</p>
        </div>
      </div>

      <p className="text-keep mt-8 max-w-3xl text-lg leading-relaxed md:text-xl">{v.answer}</p>
      <p className="mt-4 text-sm text-muted-foreground">Board: {board}.</p>

      <div className="mt-10">
        <Numbers calculations={event.calculations} />
        <NumberedList title="Conditions" items={v.conditions} />
        {v.follow_up && (
          <div className="split">
            <p className="split-label">Follow-up question</p>
            <p>{v.follow_up}</p>
          </div>
        )}
        <MoreTabs verdict={v} />
      </div>

      {feedback}
      <p className="mt-8 border-t pt-4 text-xs text-muted-foreground">
        Decision support only, not legal, tax or investment advice.
      </p>
    </section>
  );
}

function Meter({ kind }: { kind: VerdictKind }) {
  const filled = VERDICT_SQUARES[kind];
  const colour = kind === "not_viable" ? "bg-signal" : "bg-foreground";
  return (
    <span className="inline-flex gap-1.5" role="img" aria-label={`${filled} of 3`}>
      {[1, 2, 3].map((square) => (
        <span key={square}
          className={`size-4 border-2 ${square <= filled ? `${colour} border-transparent` : "border-foreground"}`} />
      ))}
    </span>
  );
}

// Each number large, with its formula under it, so the founder sees it came from code.
function Numbers({ calculations }: { calculations: Calculation[] }) {
  if (calculations.length === 0) return null;
  return (
    <div className="split">
      <p className="split-label">
        The numbers
        <span className="block font-normal text-muted-foreground">Worked out by code, not by the model</span>
      </p>
      {/* As many columns as fit at 14rem each, so a long rupee figure never breaks mid-number. */}
      <ul className="grid list-none grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-6 pl-0!">
        {calculations.map((calc, index) => {
          const value = calcValue(calc);
          return (
            <li key={index} className="mt-0! min-w-0 border-t pt-3">
              <p className="text-sm text-muted-foreground">{calcLabel(calc.name)}</p>
              {value ? (
                <p className="num mt-1 text-2xl font-light whitespace-nowrap md:text-3xl">{value}</p>
              ) : (
                <p className="mt-1 text-sm">{calc.message}</p>
              )}
              <p className="num mt-1 text-xs break-words text-muted-foreground">{calc.formula}</p>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function NumberedList({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div className="split">
      <p className="split-label">{title}</p>
      <ol className="list-none pl-0!">
        {items.map((item, index) => (
          <li key={index} className="flex gap-4">
            <span className="num w-5 shrink-0 text-muted-foreground">{index + 1}</span>
            <span className="min-w-0">{item}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

type TabKey = "next_steps" | "risks" | "assumptions" | "pivots";

const TABS: { key: TabKey; title: string }[] = [
  { key: "next_steps", title: "Next steps" },
  { key: "risks", title: "Risks" },
  { key: "assumptions", title: "Assumptions" },
  { key: "pivots", title: "Pivot ideas" },
];

// Next steps, risks, assumptions and pivot ideas in tabs; empty ones are left out.
function MoreTabs({ verdict }: { verdict: VerdictShown }) {
  const shown = TABS.filter((tab) => verdict[tab.key].length > 0);
  const [open, setOpen] = useState<TabKey | null>(null);
  const idPrefix = useId(); // tab IDs stay unique if two verdicts are on one page
  if (shown.length === 0) return null;
  const current = shown.find((tab) => tab.key === open) ?? shown[0];

  return (
    <div className="border-t pt-4">
      <div role="tablist" aria-label="More about this answer" className="flex flex-wrap gap-x-6">
        {shown.map((tab) => {
          const selected = tab.key === current.key;
          return (
            <button key={tab.key} type="button" role="tab" aria-selected={selected}
              id={`${idPrefix}-tab-${tab.key}`} aria-controls={`${idPrefix}-panel`}
              onClick={() => setOpen(tab.key)}
              className={`-mb-px min-h-11 border-b-2 text-sm font-medium transition-colors ${
                selected
                  ? "border-foreground text-foreground"
                  : "border-transparent text-muted-foreground hover:border-tan"
              }`}>
              {tab.title} <span className="num text-muted-foreground">{verdict[tab.key].length}</span>
            </button>
          );
        })}
      </div>
      <ul role="tabpanel" id={`${idPrefix}-panel`} aria-labelledby={`${idPrefix}-tab-${current.key}`}
        className="mt-4 max-w-3xl">
        {verdict[current.key].map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
