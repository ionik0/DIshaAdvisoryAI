"use client";

// The founder's plan and tokens, and everything they can buy. Paying happens on Razorpay's page.

import { getCatalogue } from "@/features/plans";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getMyPlan } from "../api";
import { CancelAutopay } from "./CancelAutopay";
import { PlanForm } from "./PlanForm";
import { TokenForm } from "./TokenForm";

export function BuyPlans() {
  const mine = useLoad("my-plan", getMyPlan);
  const catalogue = useLoad("plans", getCatalogue);
  const problem = mine.error ?? catalogue.error;
  if (problem) return <ErrorLine text={problem} />;
  if (!mine.data || !catalogue.data) return <Loading />;

  const { plans, tokens, token_bundle_size } = catalogue.data;
  const current = mine.data;
  const plansForSale = plans.filter((plan) => current.on_sale.includes(plan.id));
  const tokensForSale = tokens.filter((token) => current.tokens_on_sale.includes(token.id));

  return (
    <section>
      <p>
        Your plan: <strong>{current.plan_name}</strong>
        {current.ends_at &&
          (current.autopay
            ? `, next payment around ${dateTime(current.ends_at)}`
            : ` until ${dateTime(current.ends_at)}`)}
      </p>
      {current.tokens.map((token) => (
        <p key={token.token}>
          {token.name} tokens left: {token.left} (first one expires {dateTime(token.first_ends_at)})
        </p>
      ))}
      {current.autopay && <CancelAutopay onDone={mine.reload} />}
      {!current.autopay && plansForSale.length > 0 && (
        <PlanForm plans={plansForSale} current={current} />
      )}
      {tokensForSale.length > 0 && (
        <TokenForm tokens={tokensForSale} bundleSize={token_bundle_size} />
      )}
      {plansForSale.length === 0 && tokensForSale.length === 0 && (
        <p className="muted">Nothing can be bought right now.</p>
      )}
    </section>
  );
}
