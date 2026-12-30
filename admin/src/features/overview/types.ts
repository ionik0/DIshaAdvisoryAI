// Shapes returned by GET /api/admin/overview (backend app/features/admin/models.py).

export type PlanCount = {
  plan: string;
  plan_name: string;
  kind: "plan" | "tokens";
  on_it_now: number; // founders on this plan right now (0 for tokens)
  founders: number; // founders who ever bought it
  purchases: number;
  tokens: number; // tokens bought (0 for plans)
};

export type Overview = {
  founders: { founders: number; new_this_week: number; active_today: number };
  businesses: number;
  free_now: number;
  plans: PlanCount[]; // most bought first
  calls_waiting: number; // call requests not yet done or cancelled
};
