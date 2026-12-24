// Shapes returned by GET /api/plans (backend: app/features/plans/models.py).

export type Plan = {
  id: string;
  name: string;
  label: string | null;
  price_inr: number;
  billing: "none" | "one_time" | "monthly_autopay" | "yearly";
  agents: string[];
  models: "free" | "better" | "premium";
  refill: "daily" | "weekly" | "never" | "monthly";
  board_sessions: number;
  when_used_up: "wait_for_refill" | "buy_token" | "unlimited_standard";
  deep_research: number;
  quick_tasks: number | null;
  quick_tasks_refill: "daily" | "weekly" | "never" | "monthly";
  calls: number;
  ad_images: number;
  seats: number;
  carry_over_sessions: number;
  expires_after_months: number | null;
  expires_after_extra_days: number;
  free_months: number;
  discussion_round: boolean;
  document_upload: boolean;
  extras: string[];
  services: string[];
};

export type Token = {
  id: string;
  name: string;
  price_inr: number;
  bundle_price_inr: string; // a Decimal sent as text, for example "85.50"
  runs: string;
  valid_months: number;
};

export type Catalogue = {
  draft: boolean;
  plans: Plan[];
  tokens: Token[];
  token_bundle_size: number;
  extra_call_inr: number;
  extra_call_promo_inr: number;
};
