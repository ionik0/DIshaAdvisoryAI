"use client";

// The plan table, read from the backend (the only copy of the plan catalogue, CLAUDE.md rule 6).

import { agentName, rupees, rupeesExact } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shared/ui/table";

import { getCatalogue } from "../api";
import type { Plan } from "../types";

const BILLING: Record<Plan["billing"], string> = {
  none: "free, no payment",
  one_time: "one payment",
  monthly_autopay: "a month, autopay",
  yearly: "one payment",
};

const REFILL: Record<Plan["refill"], string> = {
  daily: "a day",
  weekly: "a week",
  never: "",
  monthly: "a month",
};

// What each model tier runs on (backend: agents/config.py and boardroom/config.py; the Free plan
// runs on Groq's free models, paid plans on Claude through Amazon Bedrock in India).
const MODELS: Record<Plan["models"], string> = {
  free: "Free models",
  better: "Claude Sonnet 5",
  premium: "Claude Opus 5 (Strategist) and Sonnet 5",
  standard: "Claude Haiku 4.5", // Pro's sessions after the month's premium ones (never listed)
};

// Board sessions, plus what happens when they run out on Pro.
function sessions(plan: Plan): string {
  const text = count(plan.board_sessions, plan.refill);
  return plan.when_used_up === "unlimited_standard"
    ? `${text}, then unlimited on standard models (fair use)`
    : text;
}

// The small line under a plan's price: how it is paid and how long it lasts.
function priceNote(plan: Plan): string {
  let text = BILLING[plan.billing];
  if (plan.expires_after_months) {
    text += `, valid ${plan.expires_after_months} months`;
    if (plan.expires_after_extra_days) text += ` + ${plan.expires_after_extra_days} days`;
  }
  if (plan.free_months) text += ` (${plan.free_months} month free)`;
  return text;
}

function yesNo(value: boolean): string {
  return value ? "✓" : "–";
}

function count(value: number | null, refill: Plan["refill"]): string {
  if (value === null) return "unlimited (fair use)";
  if (value === 0) return "–";
  return `${value} ${REFILL[refill]}`.trim();
}

export function PlanTable() {
  const { data, error, loading } = useLoad("plans", getCatalogue);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <h2 className="my-0">Compare plans</h2>
        {data.draft && <Badge variant="outline">Draft: prices and counts can still change</Badge>}
      </div>
      <Table className="min-w-[56rem] text-sm">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="sticky left-0 z-10 w-44 bg-background" />
              {data.plans.map((plan) => (
                <TableHead key={plan.id} className="h-auto py-5 align-bottom normal-case tracking-normal">
                  {plan.label && (
                    <span className="eyebrow mb-2 block text-[0.6875rem]">{plan.label}</span>
                  )}
                  <span className="block text-lg font-medium text-foreground">{plan.name}</span>
                  <span className="num mt-1 block text-3xl font-light tracking-[-0.01em] text-foreground">
                    {rupees(plan.price_inr)}
                  </span>
                  <span className="mt-1 block min-h-8 text-xs font-normal text-muted-foreground">
                    {priceNote(plan)}
                  </span>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            <Row label="Board" plans={data.plans}
              cell={(p) => p.agents.map(agentName).join(", ")} />
            <Row label="Models" plans={data.plans} cell={(p) => MODELS[p.models]} />
            <Row label="Board sessions" plans={data.plans}
              cell={sessions} />
            <Row label="Deep research" plans={data.plans}
              cell={(p) => count(p.deep_research, p.refill)} />
            <Row label="Consultant calls" plans={data.plans}
              cell={(p) => (p.calls === 0
                ? `${rupees(data.extra_call_inr)} each (${rupees(data.extra_call_promo_inr)} with a promo code)`
                : count(p.calls, p.refill))} />
            <Row label="Ad images" plans={data.plans} cell={(p) => count(p.ad_images, p.refill)} />
            <Row label="Team seats" plans={data.plans} cell={(p) => String(p.seats)} />
            <Row label="Unused sessions carry over" plans={data.plans}
              cell={(p) => (p.carry_over_sessions
                ? `up to ${p.carry_over_sessions}, to the next month only` : "–")} />
            <Row label="Discussion round" plans={data.plans}
              cell={(p) => yesNo(p.discussion_round)} />
            <Row label="Upload your own files" plans={data.plans}
              cell={(p) => yesNo(p.document_upload)} />
            <Row label="Extras" plans={data.plans} cell={(p) => p.extras.join("; ") || "–"} />
          </TableBody>
      </Table>

      <h2>Services each plan adds</h2>
      <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-3">
        {data.plans.map((plan) => (
          <section key={plan.id} className="swiss-card">
            <h3 className="mt-0 text-foreground">{plan.name}</h3>
            <ul className="text-sm text-muted-foreground">
              {plan.services.map((service) => (
                <li key={service}>{service}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>

      <section className="-mx-6 mt-16 bg-band px-6 py-10 md:-mx-10 md:px-10">
        <h2 className="mt-0">Session tokens</h2>
        <Muted>
          One more board session, any time. Buy {data.token_bundle_size} of one type for the price
          of 4.5.
        </Muted>
        <Table className="mt-6">
          <TableHeader>
            <TableRow>
              <TableHead>Token</TableHead>
              <TableHead>Price</TableHead>
              <TableHead>Bundle of {data.token_bundle_size}</TableHead>
              <TableHead>Valid</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.tokens.map((token) => (
              <TableRow key={token.id}>
                <TableCell className="font-medium">{token.name}</TableCell>
                <TableCell className="tabular-nums">{rupees(token.price_inr)}</TableCell>
                <TableCell className="tabular-nums">{rupeesExact(token.bundle_price_inr)}</TableCell>
                <TableCell>{token.valid_months} months</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>
    </>
  );
}

function Row({ label, plans, cell }: {
  label: string;
  plans: Plan[];
  cell: (plan: Plan) => string;
}) {
  return (
    <TableRow>
      {/* The row label stays in view while the table scrolls sideways on a phone. */}
      <TableHead scope="row" className="sticky left-0 z-10 h-auto bg-background py-3 align-top">{label}</TableHead>
      {plans.map((plan) => (
        <TableCell key={plan.id} className="num align-top whitespace-normal">{cell(plan)}</TableCell>
      ))}
    </TableRow>
  );
}
