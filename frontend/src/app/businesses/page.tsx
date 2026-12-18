import { BusinessesPanel } from "@/features/businesses";
import { ConsentGate } from "@/features/consent";

export default function BusinessesPage() {
  return (
    <>
      <h1>Businesses</h1>
      <ConsentGate>
        <BusinessesPanel />
      </ConsentGate>
    </>
  );
}
