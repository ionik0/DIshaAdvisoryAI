"use client";

// Light and dark mode. next-themes puts class="dark" on <html>, remembers the founder's choice in
// localStorage, starts on the computer's own setting, and runs a tiny script before the page
// paints so it never flashes the wrong colours.

import { ThemeProvider as NextThemesProvider } from "next-themes";
import type { ReactNode } from "react";

export function ThemeProvider({ children }: { children: ReactNode }) {
  return (
    <NextThemesProvider attribute="class" defaultTheme="system" enableSystem
      disableTransitionOnChange>
      {children}
    </NextThemesProvider>
  );
}
