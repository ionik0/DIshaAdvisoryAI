import { apiGet, apiPost } from "@/shared/lib/api";

import type { CallRow, CallsPage } from "./types";

/** One page of the queue: open requests oldest first, or closed ones most recent first. */
export function listCalls(closed: boolean, offset: number): Promise<CallsPage> {
  const params = new URLSearchParams({ status: closed ? "closed" : "open", offset: String(offset) });
  return apiGet<CallsPage>(`/api/admin/call-requests?${params.toString()}`);
}

/** The call took place; the call stays used. */
export function markDone(requestId: string): Promise<CallRow> {
  return apiPost<CallRow>(`/api/admin/call-requests/${encodeURIComponent(requestId)}/done`);
}

/** Cancel the request; the call goes back to the founder's plan. */
export function cancelCall(requestId: string): Promise<CallRow> {
  return apiPost<CallRow>(`/api/admin/call-requests/${encodeURIComponent(requestId)}/cancel`);
}
