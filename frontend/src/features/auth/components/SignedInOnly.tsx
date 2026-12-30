// Shows its children only to a signed-in founder, and `fallback` to everyone else.
// With dev sign-in (no Clerk) everyone counts as signed in. This only changes what is shown;
// the backend checks the token on every call.

import { Show } from "@clerk/nextjs";
import type { ReactNode } from "react";

import { DEV_SIGN_IN } from "@/shared/lib/api";

export function SignedInOnly({ children, fallback }: { children: ReactNode; fallback: ReactNode }) {
  if (DEV_SIGN_IN) return <>{children}</>;
  return (
    <Show when="signed-in" fallback={fallback}>
      {children}
    </Show>
  );
}
