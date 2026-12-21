import { apiPost } from "@/shared/lib/api";

import type { DeletionOut } from "./types";

export function deleteBusiness(businessId: string, confirmName: string): Promise<DeletionOut> {
  return apiPost<DeletionOut>(`/api/privacy/businesses/${encodeURIComponent(businessId)}/delete`, {
    confirm_name: confirmName,
  });
}

export function deleteAccount(confirm: string): Promise<DeletionOut> {
  return apiPost<DeletionOut>("/api/privacy/account/delete", { confirm });
}
