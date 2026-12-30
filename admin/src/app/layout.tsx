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
];

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <header className="sticky top-0 z-10 flex h-14 items-center gap-6 border-b bg-background px-6">
            <span className="eyebrow">Disha admin</span>
            <nav className="flex gap-4 text-sm">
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
