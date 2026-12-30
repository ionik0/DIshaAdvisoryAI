import { ConsentGate } from "@/features/consent";
import { AllSessions } from "@/features/sessions";

export default function AllSessionsPage() {
  return (
    <>
      <p className="eyebrow mb-4">Boardroom</p>
      <h1>All sessions</h1>
      <ConsentGate>
        <AllSessions />
      </ConsentGate>
    </>
  );
}
