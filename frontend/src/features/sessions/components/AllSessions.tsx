"use client";

// Every session of every business the founder owns, newest first, grouped by day.
// The backend has no "all my sessions" endpoint yet, so this asks for each business's sessions
// at the same time (one request per business; founders have only a few businesses).

import Link from "next/link";

import { type Business, listBusinesses } from "@/features/businesses";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { listSessions } from "../api";
import type { Session } from "../types";
import { SessionRows } from "./SessionList";

type Loaded = { sessions: Session[]; businessName: Map<string, string> };

async function loadAll(): Promise<Loaded> {
  const businesses: Business[] = await listBusinesses();
  const lists = await Promise.all(businesses.map((b) => listSessions(b.business_id)));
  // Sorted by time, not by text: the backend sends some times with fractions of a second.
  const sessions = lists.flat().sort((a, b) => Date.parse(b.last_active_at) - Date.parse(a.last_active_at));
  const businessName = new Map(businesses.map((b) => [b.business_id, b.name]));
  return { sessions, businessName };
}

export function AllSessions() {
  const { data, error, loading } = useLoad("all-sessions", loadAll);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  if (data.sessions.length === 0) {
    return (
      <Muted>
        No sessions yet. Open a business in <Link href="/businesses">Businesses</Link> and start one.
      </Muted>
    );
  }
  return (
    <SessionRows sessions={data.sessions}
      extra={(session) => data.businessName.get(session.business_id) ?? ""} />
  );
}
