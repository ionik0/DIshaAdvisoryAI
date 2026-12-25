import { BusinessesPanel } from "@/features/businesses";
import { ConsentGate } from "@/features/consent";

export default function BusinessesPage() {
  return (
    <>
      <p className="eyebrow mb-4">Workspace</p>
      <h1>Your businesses</h1>
      <ConsentGate>
        <BusinessesPanel />
      </ConsentGate>
    </>
  );
}
