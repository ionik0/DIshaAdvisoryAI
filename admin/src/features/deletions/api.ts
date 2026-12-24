import { apiGet, apiPost } from "@/shared/lib/api";

import type { DeletionsPage, RestoreOut } from "./types";

/** One page of deleted accounts, or businesses deleted on their own, soonest removed first. */
export function listDeletions(accounts: boolean, offset: number): Promise<DeletionsPage> {
  const params = new URLSearchParams({ kind: accounts ? "accounts" : "businesses", offset: String(offset) });
  return apiGet<DeletionsPage>(`/api/admin/deletions?${params.toString()}`);
}

/** Bring back a deleted business (inside its 30 days). */
export function restoreBusiness(businessId: string): Promise<RestoreOut> {
  return apiPost<RestoreOut>(`/api/admin/deletions/businesses/${encodeURIComponent(businessId)}/restore`);
}

/** Bring back a deleted account and the businesses deleted with it (inside its 30 days). */
export function restoreAccount(userId: string): Promise<RestoreOut> {
  return apiPost<RestoreOut>(`/api/admin/deletions/accounts/${encodeURIComponent(userId)}/restore`);
}
