import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthBar, AuthProvider } from "@/features/auth";
import { AppSidebar, ThemeProvider, ThemeToggle } from "@/features/shell";
import { CurrentBusinessProvider } from "@/shared/lib/currentBusiness";
import { Separator } from "@/shared/ui/separator";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/shared/ui/sidebar";

import "./globals.css";

export const metadata: Metadata = {
  title: "Disha AI boardroom",
  description:
    "Ask a board of AI executives one question about your business and get one answer with a verdict.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // next-themes sets class="dark" on <html> before React loads, so React must not complain.
    <html lang="en" suppressHydrationWarning>
      <body>
        <ThemeProvider>
          <AuthProvider>
            <CurrentBusinessProvider>
            <SidebarProvider>
              <AppSidebar />
              <SidebarInset className="min-w-0">
                <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-3 border-b bg-background px-4 md:px-6">
                  <SidebarTrigger className="-ml-1" />
                  <Separator orientation="vertical" className="h-5!" />
                  <span className="eyebrow hidden sm:inline">Disha AI boardroom</span>
                  <div className="ml-auto flex items-center gap-2">
                    <ThemeToggle />
                    <AuthBar />
                  </div>
                </header>
                <div className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6 md:px-10 md:py-16">
                  {children}
                </div>
                <footer className="mx-auto flex w-full max-w-6xl flex-wrap justify-between gap-x-8 gap-y-2 border-t px-4 py-6 text-sm text-muted-foreground sm:px-6 md:px-10">
                  <span>Decision support only, not legal, tax or investment advice.</span>
                  <span>Disha Startup Advisory</span>
                </footer>
              </SidebarInset>
            </SidebarProvider>
            </CurrentBusinessProvider>
          </AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
