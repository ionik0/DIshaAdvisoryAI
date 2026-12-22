// A form label with its input inside it, so the browser links them without ids.
// Used by every form (businesses, sessions, billing, boardroom, privacy).

import type { ReactNode } from "react";

import { cn } from "@/shared/lib/utils";

export function Field({ label, hint, className, children }: {
  label: ReactNode;
  hint?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={cn("grid max-w-md gap-2", className)}>
      <span className="text-xs font-medium uppercase tracking-[0.1em]">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </label>
  );
}

// A checkbox or radio with its text on the right.
export function ChoiceRow({ children }: { children: ReactNode }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-sm leading-relaxed">{children}</label>
  );
}
