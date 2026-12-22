"use client";

// The founder's plan and tokens, and everything they can buy. Paying happens on Razorpay's page.

import { getCatalogue } from "@/features/plans";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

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
    <section className="mb-12">
      <div className="grid gap-8 border-t-2 border-rule pt-6 md:grid-cols-12">
        <div className="md:col-span-5">
          <p className="eyebrow">Your plan</p>
          <p className="mt-2 text-3xl font-light tracking-[-0.01em]">{current.plan_name}</p>
          {current.ends_at && (
            <p className="mt-1 text-sm text-muted-foreground">
              {current.autopay
                ? `Next payment around ${dateTime(current.ends_at)}`
                : `Until ${dateTime(current.ends_at)}`}
            </p>
          )}
        </div>
        {current.tokens.length > 0 && (
          <ul className="grid list-none gap-3 pl-0! md:col-span-7">
            {current.tokens.map((token) => (
              <li key={token.token} className="mt-0! border-b pb-3 text-sm">
                <span className="font-medium">{token.name}</span> tokens left: {token.left}{" "}
                <span className="text-muted-foreground">
                  (first one expires {dateTime(token.first_ends_at)})
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {current.autopay && <CancelAutopay onDone={mine.reload} />}
      {!current.autopay && plansForSale.length > 0 && (
        <PlanForm plans={plansForSale} current={current} />
      )}
      {tokensForSale.length > 0 && (
        <TokenForm tokens={tokensForSale} bundleSize={token_bundle_size} />
      )}
      {plansForSale.length === 0 && tokensForSale.length === 0 && (
        <Muted>Nothing can be bought right now.</Muted>
      )}
    </section>
  );
}
