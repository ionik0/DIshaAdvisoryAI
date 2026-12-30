// How the verdict shows the numbers worked out by the backend's calculators. The value arrives
// as a Decimal string (for example "123456.50") and is only reformatted as text, never turned
// into a JavaScript number, so nothing is rounded on the way (CLAUDE.md rule 25).

import type { Calculation } from "./types";

// Calculator names from backend/app/features/calculators/service.py.
const CALC_LABELS: Record<string, string> = {
  gross_margin: "Gross margin",
  contribution_per_unit: "Contribution per unit",
  burn_rate: "Burn rate",
  runway: "Runway",
  break_even_units: "Break-even units",
  break_even_revenue: "Break-even revenue",
  cac: "CAC",
  ltv: "LTV",
  ltv_to_cac: "LTV to CAC",
  cac_payback: "CAC payback",
};

export function calcLabel(name: string): string {
  return CALC_LABELS[name] ?? name.replaceAll("_", " ");
}

/** Indian digit grouping on a digit string: "1234567" gives "12,34,567". */
function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits;
  const lastThree = digits.slice(-3);
  let rest = digits.slice(0, -3);
  const groups: string[] = [];
  while (rest.length > 2) {
    groups.unshift(rest.slice(-2));
    rest = rest.slice(0, -2);
  }
  if (rest) groups.unshift(rest);
  return `${groups.join(",")},${lastThree}`;
}

/** "123456.50" gives "1,23,456.50"; a minus sign is kept. */
function groupDecimal(value: string): string {
  const negative = value.startsWith("-");
  const [whole, fraction] = (negative ? value.slice(1) : value).split(".");
  const grouped = groupIndian(whole);
  return `${negative ? "-" : ""}${grouped}${fraction ? `.${fraction}` : ""}`;
}

/** The value with its unit, for example "₹1,23,456", "32%", "14 months", "3.2x". */
export function calcValue(calc: Calculation): string | null {
  if (calc.status !== "ok" || calc.value === null) return null;
  const value = groupDecimal(calc.value);
  switch (calc.unit) {
    case "inr":
      return `₹${value}`;
    case "percent":
      return `${value}%`;
    case "months":
      return `${value} months`;
    case "ratio":
      return `${value}x`;
    default:
      return value; // units
  }
}
