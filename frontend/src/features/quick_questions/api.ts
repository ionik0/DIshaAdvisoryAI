import { apiPost } from "@/shared/lib/api";

import type { QuickAnswer } from "./types";

export function askQuickQuestion(businessId: string, question: string): Promise<QuickAnswer> {
  return apiPost<QuickAnswer>(
    `/api/businesses/${encodeURIComponent(businessId)}/quick-questions`,
    { question },
  );
}
