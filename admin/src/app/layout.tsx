import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { AuthBar, AuthProvider } from "@/features/auth";

import "./globals.css";

export const metadata: Metadata = {
  title: "Disha admin",
  description: "Admin dashboard for the Disha team.",
  robots: { index: false, follow: false }, // keep the admin site out of search engines
};

const LINKS = [
  { href: "/", label: "Overview" },
  { href: "/founders", label: "Founders" },
  { href: "/calls", label: "Calls" },
  { href: "/deletions", label: "Deletions" },
  { href: "/activity", label: "Activity" },
  { href: "/evaluations", label: "AI evaluations" },
];

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <header className="sticky top-0 z-10 flex flex-wrap items-center gap-x-6 gap-y-2 border-b bg-background px-6 py-3">
            <span className="eyebrow">Disha admin</span>
            <nav className="order-last flex w-full flex-wrap gap-x-4 gap-y-1 text-sm lg:order-none lg:w-auto">
              {LINKS.map((link) => (
                <Link key={link.href} href={link.href} className="hover:underline">
                  {link.label}
                </Link>
              ))}
            </nav>
            <div className="ml-auto">
              <AuthBar />
            </div>
          </header>
          <main className="mx-auto w-full max-w-6xl px-6 py-10">{children}</main>
        </AuthProvider>
      </body>
    </html>
  );
}
