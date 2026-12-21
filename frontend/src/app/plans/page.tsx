import { BuyPlans } from "@/features/billing";
import { ConsentGate } from "@/features/consent";
import { PlanTable } from "@/features/plans";

export default function PlansPage() {
  return (
    <>
      <h1>Plans</h1>
      <ConsentGate>
        <BuyPlans />
      </ConsentGate>
      <PlanTable />
    </>
  );
}
