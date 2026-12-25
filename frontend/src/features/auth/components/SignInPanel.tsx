// The sign-in and sign-up pages: a short note on the left, Clerk's form on the right.
// Clerk's form runs on Clerk's servers; we never see passwords. With dev sign-in (no Clerk) the
// page only explains that the test founder is already signed in.

import { SignIn, SignUp } from "@clerk/nextjs";
import Link from "next/link";

import { DEV_SIGN_IN } from "@/shared/lib/api";

type Props = { mode: "sign-in" | "sign-up" };

const TEXT = {
  "sign-in": { title: "Sign in", line: "Welcome back. Your businesses and sessions are waiting." },
  "sign-up": { title: "Create your account", line: "Free to start. The Free plan needs no payment." },
};

export function SignInPanel({ mode }: Props) {
  const text = TEXT[mode];
  return (
    <section className="grid gap-10 border-t-2 border-rule pt-8 md:grid-cols-12">
      <div className="md:col-span-5">
        <p className="eyebrow">Disha AI boardroom</p>
        <h1 className="mt-4">{text.title}</h1>
        <p className="max-w-sm text-muted-foreground">{text.line}</p>
        <p className="mt-6 text-sm text-muted-foreground">
          {mode === "sign-in" ? (
            <>New here? <Link href="/sign-up">Create an account</Link></>
          ) : (
            <>Already have an account? <Link href="/sign-in">Sign in</Link></>
          )}
        </p>
      </div>
      <div className="min-w-0 md:col-span-7">
        {DEV_SIGN_IN ? (
          <p className="panel">
            <span>
              Dev sign-in is on, so you are already signed in as the test founder.{" "}
              <Link href="/businesses">Open your businesses</Link>.
            </span>
          </p>
        ) : mode === "sign-in" ? (
          <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" fallbackRedirectUrl="/businesses" />
        ) : (
          <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" fallbackRedirectUrl="/businesses" />
        )}
      </div>
    </section>
  );
}
