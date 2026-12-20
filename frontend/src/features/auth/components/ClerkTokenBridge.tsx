"use client";

// Hands Clerk's getToken to the shared API helper, so every backend call carries the founder's
// session token. The pages below render only after Clerk has loaded, so their first calls
// already have a token.

import { useAuth } from "@clerk/nextjs";
import type { ReactNode } from "react";

import { setTokenSource } from "@/shared/lib/api";
import { Loading } from "@/shared/ui/Status";

export function ClerkTokenBridge({ children }: { children: ReactNode }) {
  const { isLoaded, getToken } = useAuth();
  if (!isLoaded) return <Loading />;
  // Set during render, not in an effect: children's effects (their first API calls) run before
  // this component's effects would.
  setTokenSource(() => getToken());
  return <>{children}</>;
}
