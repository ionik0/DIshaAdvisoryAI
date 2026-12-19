import { apiGet, apiPost } from "@/shared/lib/api";

import type { Facts } from "./types";

function factsPath(businessId: string): string {
  return `/api/businesses/${encodeURIComponent(businessId)}/facts`;
}

export function getFacts(businessId: string): Promise<Facts> {
  return apiGet<Facts>(factsPath(businessId));
}

export function confirmFact(businessId: string, factId: string): Promise<unknown> {
  return apiPost(`${factsPath(businessId)}/${encodeURIComponent(factId)}/confirm`, {});
}

export function rejectFact(businessId: string, factId: string): Promise<unknown> {
  return apiPost(`${factsPath(businessId)}/${encodeURIComponent(factId)}/reject`, {});
}
