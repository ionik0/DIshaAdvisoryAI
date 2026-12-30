import { SignInPanel } from "@/features/auth";

// The catch-all route lets Clerk use the steps under /sign-up (for example email verification).
export default function SignUpPage() {
  return <SignInPanel mode="sign-up" />;
}
