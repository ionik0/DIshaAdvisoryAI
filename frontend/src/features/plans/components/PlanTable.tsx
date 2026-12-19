"use client";

// The plan table, read from the backend (the only copy of the plan catalogue, CLAUDE.md rule 6).

import { agentName, rupees, rupeesExact } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getCatalogue } from "../api";
import type { Plan } from "../types";

const BILLING: Record<Plan["billing"], string> = {
  none: "",
  one_time: "one-time",
  monthly_autopay: "a month",
  yearly_autopay: "a year",
};

const REFILL: Record<Plan["refill"], string> = {
  daily: "a day",
  weekly: "a week",
  never: "",
  monthly: "a month",
};

function price(plan: Plan): string {
  let text = `${rupees(plan.price_inr)} ${BILLING[plan.billing]}`.trim();
  if (plan.expires_after_months) {
    text += `, valid ${plan.expires_after_months} months`;
    if (plan.expires_after_extra_days) text += ` + ${plan.expires_after_extra_days} days`;
  }
  if (plan.free_months) text += `, ${plan.free_months} month free`;
  return text;
}

function count(value: number | null, refill: Plan["refill"]): string {
  if (value === null) return "unlimited (fair use)";
  if (value === 0) return "-";
  return `${value} ${REFILL[refill]}`.trim();
}

export function PlanTable() {
  const { data, error, loading } = useLoad("plans", getCatalogue);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      {data.draft && <p className="muted">Draft: prices and counts can still change.</p>}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th />
              {data.plans.map((plan) => (
                <th key={plan.id}>
                  {plan.name}
                  {plan.label && <div className="muted">{plan.label}</div>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <Row label="Price" plans={data.plans} cell={price} />
            <Row label="Board" plans={data.plans}
              cell={(p) => p.agents.map(agentName).join(", ")} />
            <Row label="Models" plans={data.plans} cell={(p) => p.models} />
            <Row label="Board sessions" plans={data.plans}
              cell={(p) => count(p.board_sessions, p.refill)} />
            <Row label="Deep research" plans={data.plans}
              cell={(p) => count(p.deep_research, p.refill)} />
            <Row label="Quick tasks" plans={data.plans}
              cell={(p) => count(p.quick_tasks, p.quick_tasks_refill)} />
            <Row label="Consultant calls" plans={data.plans}
              cell={(p) => (p.calls === 0
                ? `${rupees(data.extra_call_inr)} each (${rupees(data.extra_call_promo_inr)} with a promo code)`
                : count(p.calls, p.refill))} />
            <Row label="Ad images" plans={data.plans} cell={(p) => count(p.ad_images, p.refill)} />
            <Row label="Team seats" plans={data.plans} cell={(p) => String(p.seats)} />
            <Row label="Unused sessions carry over" plans={data.plans}
              cell={(p) => (p.carry_over_sessions ? `up to ${p.carry_over_sessions}` : "-")} />
            <Row label="Discussion round" plans={data.plans}
              cell={(p) => (p.discussion_round ? "yes" : "no")} />
            <Row label="Extras" plans={data.plans} cell={(p) => p.extras.join("; ") || "-"} />
          </tbody>
        </table>
      </div>

      <h2>Services each plan adds</h2>
      {data.plans.map((plan) => (
        <section key={plan.id}>
          <h3>{plan.name}</h3>
          <ul>
            {plan.services.map((service) => (
              <li key={service}>{service}</li>
            ))}
          </ul>
        </section>
      ))}

      <h2>Session tokens</h2>
      <p className="muted">
        One more board session, any time. Buy {data.token_bundle_size} of one type for the price
        of 4.5.
      </p>
      <table>
        <thead>
          <tr>
            <th>Token</th>
            <th>Price</th>
            <th>Bundle of {data.token_bundle_size}</th>
            <th>Valid</th>
          </tr>
        </thead>
        <tbody>
          {data.tokens.map((token) => (
            <tr key={token.id}>
              <td>{token.name}</td>
              <td>{rupees(token.price_inr)}</td>
              <td>{rupeesExact(token.bundle_price_inr)}</td>
              <td>{token.valid_months} months</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Row({ label, plans, cell }: {
  label: string;
  plans: Plan[];
  cell: (plan: Plan) => string;
}) {
  return (
    <tr>
      <th scope="row">{label}</th>
      {plans.map((plan) => (
        <td key={plan.id}>{cell(plan)}</td>
      ))}
    </tr>
  );
}
