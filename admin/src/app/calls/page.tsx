import { CallsQueue } from "@/features/calls";

export default function CallsPage() {
  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-bold">Call requests</h1>
      <CallsQueue />
    </div>
  );
}
