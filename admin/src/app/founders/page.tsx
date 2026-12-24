import { FoundersList } from "@/features/founders";

export default function FoundersPage() {
  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-bold">Founders</h1>
      <FoundersList />
    </div>
  );
}
