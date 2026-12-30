import { apiGet, apiPost } from "@/shared/lib/api";

import type { CallRequest, ConsultantPage } from "./types";

function requestsPath(businessId: string): string {
  return `/api/businesses/${encodeURIComponent(businessId)}/call-requests`;
}

export function getConsultantPage(): Promise<ConsultantPage> {
  return apiGet<ConsultantPage>("/api/consultant");
}

export function getCallRequests(businessId: string): Promise<CallRequest[]> {
  return apiGet<CallRequest[]>(requestsPath(businessId));
}

/** Takes one of the plan's included calls. `note` may be empty. */
export function requestCall(businessId: string, note: string): Promise<CallRequest> {
  return apiPost<CallRequest>(requestsPath(businessId), { note: note.trim() || null });
}

/** Cancels an open request; the call goes back to the plan. */
export function cancelCallRequest(businessId: string, requestId: string): Promise<CallRequest> {
  return apiPost<CallRequest>(
    `${requestsPath(businessId)}/${encodeURIComponent(requestId)}/cancel`, {},
  );
}
