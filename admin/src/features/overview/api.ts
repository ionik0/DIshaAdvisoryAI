import { apiGet } from "@/shared/lib/api";

import type { Overview } from "./types";

export function getOverview(): Promise<Overview> {
  return apiGet<Overview>("/api/admin/overview");
}
