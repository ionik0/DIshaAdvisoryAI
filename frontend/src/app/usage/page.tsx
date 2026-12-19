import { ConsentGate } from "@/features/consent";
import { UsageView } from "@/features/quotas";

export default function UsagePage() {
  return (
    <>
      <h1>My usage</h1>
      <ConsentGate>
        <UsageView />
      </ConsentGate>
    </>
  );
}
