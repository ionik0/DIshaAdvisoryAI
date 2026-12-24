import { ConsentGate } from "@/features/consent";
import { CallPage } from "@/features/consultant";

export default function PersonalisedCallPage() {
  return (
    <>
      <h1>Talk to a Disha consultant</h1>
      <ConsentGate>
        <CallPage />
      </ConsentGate>
    </>
  );
}
