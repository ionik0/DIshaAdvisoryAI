// Runs before every page request (Next.js 16 calls this file "proxy"; it used to be "middleware").
//
// Clerk reads the session cookie here, so pages can tell who is signed in. Pages with a founder's
// own data need sign-in; Clerk sends signed-out visitors to sign in. This only guards pages: the
// backend checks the Clerk token on every API call itself and never trusts the frontend.
//
// With NEXT_PUBLIC_DEV_SIGN_IN=true (local testing without Clerk) nothing is checked here and the
// backend's development token is used instead (src/shared/lib/api.ts).

import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";

const DEV_SIGN_IN = process.env.NEXT_PUBLIC_DEV_SIGN_IN === "true";

const needsSignIn = createRouteMatcher([
  "/businesses(.*)",
  "/sessions(.*)",
  "/usage(.*)",
  "/account(.*)",
  "/call(.*)",
  "/plans/paid(.*)",
]);

// Signed-out visitors are sent to our own sign-in page (app/sign-in), which stays public.
const withClerk = clerkMiddleware(
  async (auth, request) => {
    if (needsSignIn(request)) await auth.protect();
  },
  { signInUrl: "/sign-in", signUpUrl: "/sign-up" },
);

function passThrough(): NextResponse {
  return NextResponse.next();
}

export default DEV_SIGN_IN ? passThrough : withClerk;

export const config = {
  // Pages only: not Next.js internals, static files, or /api (forwarded to the backend, which
  // checks the token itself).
  matcher: [
    "/((?!_next|api|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
  ],
};
