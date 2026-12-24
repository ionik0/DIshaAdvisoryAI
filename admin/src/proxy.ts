// Runs before every page request (Next.js 16 calls this file "proxy").
//
// Every admin page needs sign-in, so Clerk sends signed-out visitors to sign in. This only guards
// pages: the admin backend checks on every call that the signed-in person is on its admin list
// (ADMIN_USER_IDS) and answers 404 to anyone else. A private URL is not protection.
//
// With NEXT_PUBLIC_DEV_SIGN_IN=true (local testing without Clerk) nothing is checked here and the
// backend's development token is used instead (src/shared/lib/api.ts).

import { clerkMiddleware } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";

const DEV_SIGN_IN = process.env.NEXT_PUBLIC_DEV_SIGN_IN === "true";

const withClerk = clerkMiddleware(async (auth) => {
  await auth.protect();
});

function passThrough(): NextResponse {
  return NextResponse.next();
}

export default DEV_SIGN_IN ? passThrough : withClerk;

export const config = {
  // Pages only: not Next.js internals, static files, or /api (forwarded to the backend, which
  // checks the token itself).
  matcher: ["/((?!_next|api|[^?]*\\.(?:css|js(?!on)|png|svg|ico|woff2?)).*)"],
};
