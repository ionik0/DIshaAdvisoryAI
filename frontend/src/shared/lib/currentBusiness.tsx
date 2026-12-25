"use client";

// Which business the page on screen belongs to, so the left menu can list that business's
// sessions. A business page and a session page say which business they show; every other page
// leaves it empty. Shared because three features use it: shell reads it, businesses and
// boardroom set it. It holds only an ID the page already loaded from the backend; the backend
// still checks ownership on every call.

import { createContext, type ReactNode, useContext, useEffect, useState } from "react";

type CurrentBusiness = {
  businessId: string | null;
  setBusinessId: (id: string | null) => void;
};

const Context = createContext<CurrentBusiness>({ businessId: null, setBusinessId: () => {} });

export function CurrentBusinessProvider({ children }: { children: ReactNode }) {
  const [businessId, setBusinessId] = useState<string | null>(null);
  return <Context.Provider value={{ businessId, setBusinessId }}>{children}</Context.Provider>;
}

/** The business of the page on screen, or null. */
export function useCurrentBusiness(): string | null {
  return useContext(Context).businessId;
}

/** Call from a page's component: marks its business while it is on screen. */
export function useMarkCurrentBusiness(businessId: string | null): void {
  const { setBusinessId } = useContext(Context);
  useEffect(() => {
    setBusinessId(businessId);
    return () => setBusinessId(null);
  }, [businessId, setBusinessId]);
}
