// Shape returned by GET /api/admin/activity (backend app/features/admin/models.py).

export type Activity = {
  activity_id: string;
  admin_user_id: string;
  action:
    | "listed_founders"
    | "searched_founders"
    | "viewed_founder"
    | "checked_payment"
    | "marked_call_done"
    | "cancelled_call"
    | "restored_business"
    | "restored_account";
  subject_user_id: string | null; // the founder it was about; null after their account is deleted
  created_at: string;
};
