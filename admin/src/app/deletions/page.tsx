import { DeletionsList } from "@/features/deletions";

export default function DeletionsPage() {
  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-bold">Deletions</h1>
      <DeletionsList />
    </div>
  );
}
