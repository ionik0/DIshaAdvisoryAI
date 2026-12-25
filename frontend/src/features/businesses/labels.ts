// The backend stores industry and size as codes (for example "food-beverage"); its form options
// give the names to show. Until they load, the code is shown.

import type { FormOptions } from "./types";

export type Labels = { industry: (code: string) => string; size: (code: string) => string };

export function labelsFrom(options: FormOptions | null): Labels {
  const industries = new Map(options?.industries.map((o) => [o.value, o.label]) ?? []);
  const sizes = new Map(options?.sizes.map((o) => [o.value, o.label]) ?? []);
  return {
    industry: (code) => industries.get(code) ?? code,
    size: (code) => sizes.get(code) ?? code,
  };
}
