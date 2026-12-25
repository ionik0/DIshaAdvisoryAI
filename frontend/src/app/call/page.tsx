import { ConsentGate } from "@/features/consent";
import { CallPage } from "@/features/consultant";

export default function PersonalisedCallPage() {
  return (
    <>
      <p className="eyebrow mb-4">Personalised Call</p>
      <h1>Talk to a Disha consultant</h1>
      <ConsentGate>
        <CallPage />
      </ConsentGate>
    </>
  );
}
