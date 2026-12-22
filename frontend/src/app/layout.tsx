import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { AuthBar, AuthProvider } from "@/features/auth";

import "./globals.css";

export const metadata: Metadata = {
  title: "Disha AI boardroom (development)",
  description: "Minimal frontend for trying the Disha AI backend locally.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <header>
            <strong>Disha AI</strong>
            <nav>
              <Link href="/">Home</Link>
              <Link href="/plans">Plans</Link>
              <Link href="/businesses">Businesses</Link>
              <Link href="/usage">My usage</Link>
              <Link href="/account">Account</Link>
            </nav>
            <AuthBar />
          </header>
          <main>{children}</main>
        </AuthProvider>
        <footer className="muted">
          Decision support only, not legal, tax or investment advice.
        </footer>
      </body>
    </html>
  );
}
