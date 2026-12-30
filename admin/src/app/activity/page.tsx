import { ActivityList } from "@/features/activity";

export default function ActivityPage() {
  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-bold">Activity</h1>
      <ActivityList />
    </div>
  );
}
