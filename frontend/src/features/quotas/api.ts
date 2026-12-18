import { apiGet } from "@/shared/lib/api";

import type { Usage } from "./types";

export function getMyUsage(): Promise<Usage> {
  return apiGet<Usage>("/api/quotas/me");
}
