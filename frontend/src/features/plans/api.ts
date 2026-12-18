import { apiGet } from "@/shared/lib/api";

import type { Catalogue } from "./types";

export function getCatalogue(): Promise<Catalogue> {
  return apiGet<Catalogue>("/api/plans");
}
