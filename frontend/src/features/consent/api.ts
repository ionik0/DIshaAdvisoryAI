import { apiGet, apiPost } from "@/shared/lib/api";

import type { ConsentInput, ConsentStatus } from "./types";

export function getConsent(): Promise<ConsentStatus> {
  return apiGet<ConsentStatus>("/api/consent");
}

export function giveConsent(choice: ConsentInput): Promise<ConsentStatus> {
  return apiPost<ConsentStatus>("/api/consent", choice);
}
