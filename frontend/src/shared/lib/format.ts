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

export function timeOnly(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", { timeStyle: "short" });
}

/** "Today", "Yesterday", or a date such as "12 Dec 2026", in the browser's own time zone. */
export function dayLabel(iso: string): string {
  const day = new Date(iso);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (day.toDateString() === today.toDateString()) return "Today";
  if (day.toDateString() === yesterday.toDateString()) return "Yesterday";
  return day.toLocaleDateString("en-IN", { dateStyle: "medium" });
}

/** Items in groups by day, keeping their order; each group is labelled with dayLabel. */
export function groupByDay<T>(items: T[], dateOf: (item: T) => string): { day: string; items: T[] }[] {
  const groups: { day: string; items: T[] }[] = [];
  const byDay = new Map<string, T[]>(); // looked up by key, not by scanning (rule 34)
  for (const item of items) {
    const day = dayLabel(dateOf(item));
    let list = byDay.get(day);
    if (!list) {
      list = [];
      byDay.set(day, list);
      groups.push({ day, items: list });
    }
    list.push(item);
  }
  return groups;
}
