import { SignInPanel } from "@/features/auth";

// The catch-all route lets Clerk use the steps under /sign-in (for example /sign-in/factor-one).
export default function SignInPage() {
  return <SignInPanel mode="sign-in" />;
}
