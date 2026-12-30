// Wraps the admin site in Clerk sign-in (the same Clerk app as the founders' site). Clerk reads
// its keys from NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY (admin/.env.local, never
// committed). Copied from frontend/src/features/auth.
// With NEXT_PUBLIC_DEV_SIGN_IN=true, Clerk is not loaded at all (local testing without Clerk).

import { ClerkProvider } from "@clerk/nextjs";
import type { ReactNode } from "react";

import { DEV_SIGN_IN } from "@/shared/lib/api";

import { ClerkTokenBridge } from "./ClerkTokenBridge";

// Clerk's sign-in box in the same Swiss look: black, square corners, Helvetica.
// Its own light colours stay in dark mode (theming it dark needs the extra @clerk/themes package).
const CLERK_LOOK = {
  variables: {
    colorPrimary: "#000000",
    borderRadius: "0rem",
    fontFamily: '"Helvetica Neue", Helvetica, Arial, sans-serif',
  },
};

export function AuthProvider({ children }: { children: ReactNode }) {
  if (DEV_SIGN_IN) return <>{children}</>;
  return (
    <ClerkProvider appearance={CLERK_LOOK}>
      <ClerkTokenBridge>{children}</ClerkTokenBridge>
    </ClerkProvider>
  );
}
