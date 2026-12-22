// Shapes of /api/billing (backend: app/features/billing/models.py).

export type TokensLeft = {
  token: string;
  name: string;
  left: number;
  first_ends_at: string;
};

export type MyPlan = {
  plan: string;
  plan_name: string;
  ends_at: string | null; // null on Free
  autopay: boolean; // true: the next month is charged by itself at ends_at
  tokens: TokensLeft[];
  on_sale: string[]; // plan ids that can be bought now
  tokens_on_sale: string[]; // token ids that can be bought now
};

export type Checkout = {
  order_id: string;
  payment_url: string;
  comes_back: boolean; // false for autopay: Razorpay's page doesn't send the founder back
};

export type Order = {
  order_id: string;
  plan: string;
  tokens: number; // 0 when a plan was bought
  autopay: boolean;
  status: "pending" | "paid";
  payment_url: string | null; // only while not paid
  ends_at: string | null;
};
