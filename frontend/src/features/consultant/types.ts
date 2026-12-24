// Shapes from the backend consultant feature (backend: app/features/consultant/models.py).

export type CallStatus = "requested" | "done" | "cancelled";

export type CallRequest = {
  request_id: string;
  business_id: string;
  note: string | null;
  status: CallStatus;
  created_at: string;
  closed_at: string | null;
};

export type Contact = {
  phone: string | null; // null until Disha gives it
  email: string | null;
  topmate_url: string | null; // where extra calls are booked and paid
};

export type ConsultantPage = {
  contact: Contact;
  calls_in_plan: number; // 0 on Free
  calls_left: number;
  refills_at: string | null; // null: the plan's calls never refill
  extra_call_inr: number;
  extra_call_promo_inr: number;
};
