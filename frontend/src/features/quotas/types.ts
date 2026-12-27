// Shape of GET /api/quotas/me (backend: app/features/quotas/models.py).

export type Kind = "board_session" | "deep_research" | "call";

export type Allowance = {
  kind: Kind;
  limit: number | null; // null: no fixed limit (fair use); includes sessions carried over
  used: number;
  left: number | null;
  refills_at: string | null;
  carried_over: number; // unused sessions brought from last month (Pro)
  standard_after: boolean; // when these run out, sessions go on with standard models (Pro)
};

export type FairUse = { kind: Kind; limit_per_day: number; used_today: number };

export type Usage = {
  plan: string;
  plan_ends_at: string | null; // null on Free
  allowances: Allowance[];
  fair_use: FairUse[];
};
