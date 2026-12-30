// Sign-in button when signed out, the account menu (profile, sign out) when signed in.
// Must be inside AuthProvider.

import { Show, UserButton } from "@clerk/nextjs";
import Link from "next/link";

import { DEV_SIGN_IN } from "@/shared/lib/api";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";

export function AuthBar() {
  if (DEV_SIGN_IN) {
    return (
      <Badge variant="outline">
        <span className="sm:hidden">Dev sign-in</span>
        <span className="hidden sm:inline">Test founder (dev sign-in)</span>
      </Badge>
    );
  }
  return (
    <span className="flex items-center">
      <Show when="signed-out">
        <Button asChild size="sm">
          <Link href="/sign-in">Sign in</Link>
        </Button>
      </Show>
      <Show when="signed-in">
        <UserButton />
      </Show>
    </span>
  );
}
