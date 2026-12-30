// Loading and error lines, the same on every page.

import { CircleAlertIcon, LoaderCircleIcon } from "lucide-react";

export function Loading({ text = "Loading..." }: { text?: string }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <LoaderCircleIcon className="size-4 animate-spin" aria-hidden="true" />
      {text}
    </p>
  );
}

export function ErrorLine({ text }: { text: string }) {
  return (
    <p role="alert" className="my-3 flex items-start gap-2 border-t-2 border-destructive pt-2 text-sm text-destructive">
      <CircleAlertIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}

// Grey helper text under a heading or a form.
export function Muted({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}
