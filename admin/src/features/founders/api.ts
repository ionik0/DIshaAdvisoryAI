import { apiGet } from "@/shared/lib/api";

import type { FounderDetail, FoundersPage } from "./types";

/** One page of founders, newest first. `search` matches name or email (Clerk does the search). */
export function listFounders(search: string, offset: number): Promise<FoundersPage> {
  const params = new URLSearchParams({ offset: String(offset) });
  if (search !== "") params.set("q", search);
  return apiGet<FoundersPage>(`/api/admin/founders?${params.toString()}`);
}

export function getFounder(userId: string): Promise<FounderDetail> {
  return apiGet<FounderDetail>(`/api/admin/founders/${encodeURIComponent(userId)}`);
}
