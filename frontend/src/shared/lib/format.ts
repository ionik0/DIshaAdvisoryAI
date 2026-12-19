// Display helpers used by more than one feature.

const AGENT_NAMES: Record<string, string> = {
  strategist: "Strategist",
  cmo: "CMO",
  cfo: "CFO",
  funding_finder: "Funding Finder",
  ceo: "CEO",
  coo: "COO",
  cco: "CCO",
};

export function agentName(role: string): string {
  return AGENT_NAMES[role] ?? role;
}

/** Whole rupees with Indian grouping: 29999 gives "₹29,999". */
export function rupees(amount: number): string {
  return `₹${new Intl.NumberFormat("en-IN").format(amount)}`;
}

/** Rupees with paise, kept exactly as the backend sent them (a Decimal string such as "85.50"). */
export function rupeesExact(amount: string): string {
  return `₹${amount}`;
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
}
