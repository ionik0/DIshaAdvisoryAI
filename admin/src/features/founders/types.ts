// Shapes returned by GET /api/admin/founders and /api/admin/founders/{id}
// (backend app/features/admin/models.py). Dates come as ISO strings in UTC.

export type FounderRow = {
  user_id: string;
  name: string | null;
  email: string | null;
  signed_up_at: string | null; // Clerk account created
  joined_at: string | null; // accepted the terms here; null: signed up but never got that far
  last_seen_on: string | null; // YYYY-MM-DD
  plan: string;
  plan_name: string;
  plan_ends_at: string | null; // the due date; null on Free
  deleting: boolean; // deleted their account; it waits out its 30 days
};

export type FoundersPage = {
  founders: FounderRow[];
  offset: number;
  has_more: boolean;
};

export type TokensLeft = { token: string; name: string; left: number; first_ends_at: string };

export type Payment = {
  order_id: string;
  plan: string;
  tokens: number; // 0 for a plan
  amount_inr: string; // a decimal sent as text, e.g. "499.00", so no rounding happens
  status: "pending" | "paid";
  autopay: boolean;
  created_at: string;
  paid_at: string | null;
  plan_ends_at: string | null;
};

export type AutopaySetup = {
  subscription_id: string;
  plan: string;
  amount_inr: string; // each month, a decimal sent as text
  status: "created" | "active" | "ended"; // created: no month received yet
  created_at: string;
};

/** What "Check with Razorpay" found. */
export type PaymentCheck = {
  order_id: string;
  autopay: boolean;
  outcome: "already_paid" | "now_paid" | "not_paid" | "does_not_match" | "ended";
  plan_ends_at: string | null;
};

export type FounderDetail = {
  user_id: string;
  name: string | null;
  email: string | null;
  signed_up_at: string | null;
  joined_at: string | null;
  last_seen_on: string | null;
  deleting: boolean;
  businesses: number;
  billing: {
    plan: string;
    plan_name: string;
    started_at: string | null;
    ends_at: string | null;
    autopay: boolean;
    tokens: TokensLeft[];
    payments: Payment[]; // newest first, at most 20
    autopay_setups: AutopaySetup[]; // Pro monthly, newest first, at most 10
  };
};
