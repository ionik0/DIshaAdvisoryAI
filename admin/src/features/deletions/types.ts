// Shapes returned by /api/admin/deletions (backend app/features/admin/models.py).

export type DeletionRow = {
  kind: "account" | "business";
  user_id: string;
  name: string | null; // from Clerk; null when Clerk is not set up or not reachable
  email: string | null;
  business_id: string | null; // null for an account
  business_name: string | null; // null for an account
  businesses: number; // an account: businesses deleted with it (Restore brings them back too)
  deleted_at: string;
  removed_after: string; // the next run of the deletion job after this removes it for good
  can_restore: boolean; // false: past 30 days
};

export type DeletionsPage = {
  deletions: DeletionRow[];
  offset: number;
  has_more: boolean;
  names_shown: boolean;
};

export type RestoreOut = {
  restored: boolean;
  message: string; // why not, when restored is false
};
