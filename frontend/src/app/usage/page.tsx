import { ConsentGate } from "@/features/consent";
import { UsageView } from "@/features/quotas";

export default function UsagePage() {
  return (
    <>
      <p className="eyebrow mb-4">Workspace</p>
      <h1>My usage</h1>
      <ConsentGate>
        <UsageView />
      </ConsentGate>
    </>
  );
}
