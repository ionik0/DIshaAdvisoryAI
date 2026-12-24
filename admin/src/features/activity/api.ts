import { apiGet } from "@/shared/lib/api";

import type { Activity } from "./types";

/** The last 50 things admins did, newest first. */
export function listActivity(): Promise<Activity[]> {
  return apiGet<Activity[]>("/api/admin/activity");
}
