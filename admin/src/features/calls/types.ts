// Shapes returned by /api/admin/call-requests (backend app/features/admin/models.py).

export type CallStatus = "requested" | "done" | "cancelled";

export type CallRow = {
  request_id: string;
  user_id: string | null;
  name: string | null; // from Clerk; null when Clerk is not set up or not reachable
  email: string | null;
  business_id: string;
  business_name: string | null;
  note: string | null; // written by the founder
  status: CallStatus;
  created_at: string;
  closed_at: string | null;
};

export type CallsPage = {
  calls: CallRow[];
  offset: number;
  has_more: boolean;
  names_shown: boolean;
};
