// Shape of GET /api/quotas/me (backend: app/features/quotas/models.py).

export type Kind = "board_session" | "deep_research" | "quick_task" | "call";

export type Allowance = {
  kind: Kind;
  limit: number | null; // null: no fixed limit (fair use)
  used: number;
  left: number | null;
  refills_at: string | null;
};

export type FairUse = { kind: Kind; limit_per_day: number; used_today: number };

export type Usage = {
  plan: string;
  plan_ends_at: string | null; // null on Free
  allowances: Allowance[];
  fair_use: FairUse[];
};
