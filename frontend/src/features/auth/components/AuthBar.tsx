// Sign-in button when signed out, the account menu (profile, sign out) when signed in.
// Must be inside AuthProvider.

import { Show, SignInButton, UserButton } from "@clerk/nextjs";

import { DEV_SIGN_IN } from "@/shared/lib/api";

export function AuthBar() {
  if (DEV_SIGN_IN) return <span className="auth-bar muted">Test founder (dev sign-in)</span>;
  return (
    <span className="auth-bar">
      <Show when="signed-out">
        <SignInButton mode="modal">
          <button type="button">Sign in</button>
        </SignInButton>
      </Show>
      <Show when="signed-in">
        <UserButton />
      </Show>
    </span>
  );
}
