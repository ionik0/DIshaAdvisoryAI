// The board's one consolidated answer with its verdict. Text only (React escapes it).

import { agentName } from "@/shared/lib/format";

import type { VerdictEvent, VerdictKind } from "../types";

const VERDICT_TEXT: Record<VerdictKind, string> = {
  viable: "Viable",
  viable_with_conditions: "Viable with conditions",
  not_viable: "Not viable",
};

export function VerdictView({ event }: { event: VerdictEvent }) {
  const v = event.verdict;
  return (
    <section className="box">
      <h2>Verdict: {VERDICT_TEXT[v.verdict]}</h2>
      <p className="muted">
        Confidence: {v.confidence}. Board: Strategist
        {event.agents.length > 0 && `, ${event.agents.map(agentName).join(", ")}`}.
      </p>
      <p className="text">{v.answer}</p>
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
                {calc.message} <span className="muted">({calc.formula})</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="muted">Decision support only, not legal, tax or investment advice.</p>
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
