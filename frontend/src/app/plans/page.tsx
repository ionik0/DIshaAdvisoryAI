import Link from "next/link";

import { SignedInOnly } from "@/features/auth";
import { BuyPlans } from "@/features/billing";
import { ConsentGate } from "@/features/consent";
import { PlanTable } from "@/features/plans";

export default function PlansPage() {
  return (
    <>
      <p className="eyebrow mb-4">Plans</p>
      <h1>Choose who sits on your board</h1>
      <p className="mb-10 max-w-2xl text-muted-foreground">
        Your plan decides which executives join the Strategist, which models they run on, and how
        many sessions you get. Every plan gives one answer with a verdict.
      </p>
      <SignedInOnly
        fallback={
          <p className="panel">
            <span>
              <Link href="/sign-in">Sign in</Link> to see your plan and buy a plan or session tokens.
            </span>
          </p>
        }>
        <ConsentGate>
          <BuyPlans />
        </ConsentGate>
      </SignedInOnly>
      <PlanTable />
    </>
  );
}
