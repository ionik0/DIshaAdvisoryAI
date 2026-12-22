// The board's one consolidated answer with its verdict. Text only (React escapes it).

import type { ReactNode } from "react";

import { agentName } from "@/shared/lib/format";

import type { VerdictEvent, VerdictKind } from "../types";

const VERDICT_TEXT: Record<VerdictKind, string> = {
  viable: "Viable",
  viable_with_conditions: "Viable with conditions",
  not_viable: "Not viable",
};

type Props = {
  event: VerdictEvent;
  feedback?: ReactNode; // the Helpful and Wrong buttons for this answer
};

export function VerdictView({ event, feedback }: Props) {
  const v = event.verdict;
  return (
    <section className="my-10 border-t-2 border-rule pt-6">
      <p className="eyebrow">Verdict</p>
      <h2 className="mt-2 text-4xl">{VERDICT_TEXT[v.verdict]}</h2>
      <p className="text-sm text-muted-foreground">
        Confidence: {v.confidence}. Board: Strategist
        {event.agents.length > 0 && `, ${event.agents.map(agentName).join(", ")}`}.
      </p>
      <p className="text-keep mt-6 max-w-3xl text-base leading-relaxed">{v.answer}</p>
      <Items title="Conditions" items={v.conditions} />
      <Items title="Next steps" items={v.next_steps} />
      <Items title="Risks" items={v.risks} />
      <Items title="Assumptions" items={v.assumptions} />
      <Items title="Pivot ideas" items={v.pivots} />
      {v.follow_up && <p><strong>Follow-up:</strong> {v.follow_up}</p>}
      {event.calculations.length > 0 && (
        <>
          <h3>Numbers (worked out by code, not by the model)</h3>
          <ul>
            {event.calculations.map((calc, index) => (
              <li key={index}>
                {calc.message} <span className="text-muted-foreground">({calc.formula})</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {feedback}
      <p className="mt-8 border-t pt-4 text-xs text-muted-foreground">
        Decision support only, not legal, tax or investment advice.
      </p>
    </section>
  );
}

function Items({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul>
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </>
  );
}
