// Wraps the app in Clerk sign-in. Clerk reads its keys from NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY
// and CLERK_SECRET_KEY (frontend/.env.local, never committed).
// With NEXT_PUBLIC_DEV_SIGN_IN=true, Clerk is not loaded at all (local testing without Clerk).

import { ClerkProvider } from "@clerk/nextjs";
import type { ReactNode } from "react";

import { DEV_SIGN_IN } from "@/shared/lib/api";

import { ClerkTokenBridge } from "./ClerkTokenBridge";

export function AuthProvider({ children }: { children: ReactNode }) {
  if (DEV_SIGN_IN) return <>{children}</>;
  return (
    <ClerkProvider>
      <ClerkTokenBridge>{children}</ClerkTokenBridge>
    </ClerkProvider>
  );
}
