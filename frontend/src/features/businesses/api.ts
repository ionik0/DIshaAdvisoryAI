import { apiGet, apiPost } from "@/shared/lib/api";

import type { Business, BusinessInput, FormOptions } from "./types";

export function listBusinesses(): Promise<Business[]> {
  return apiGet<Business[]>("/api/businesses");
}

export function getBusiness(businessId: string): Promise<Business> {
  return apiGet<Business>(`/api/businesses/${encodeURIComponent(businessId)}`);
}

export function createBusiness(input: BusinessInput): Promise<Business> {
  return apiPost<Business>("/api/businesses", input);
}

export function getFormOptions(): Promise<FormOptions> {
  return apiGet<FormOptions>("/api/businesses/form-options");
}
