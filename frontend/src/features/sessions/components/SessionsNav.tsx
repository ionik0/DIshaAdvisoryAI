"use client";

// The sessions of the business on screen, in the left menu, grouped by day, with + New session.
// Shown only on a business page or a session page (they mark their business).

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { useCurrentBusiness } from "@/shared/lib/currentBusiness";
import { groupByDay } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { PlusIcon } from "lucide-react";

import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/shared/ui/sidebar";

import { listSessions, startSession } from "../api";

const SHOWN = 12; // the rest are on the business page and All sessions

export function SessionsNav() {
  const businessId = useCurrentBusiness();
  if (!businessId) return null;
  // A new key per business, so the list loads again when the founder moves to another one.
  return <BusinessSessions key={businessId} businessId={businessId} />;
}

function BusinessSessions({ businessId }: { businessId: string }) {
  const pathname = usePathname();
  const router = useRouter();
  // Reloaded when the page changes, so a session started or asked in just now is listed.
  const { data } = useLoad(`nav-sessions:${businessId}:${pathname}`, () => listSessions(businessId));
  const [starting, setStarting] = useState(false);

  async function startNew() {
    setStarting(true);
    try {
      const session = await startSession(businessId, "");
      router.push(`/sessions/${encodeURIComponent(session.chat_id)}`);
    } catch {
      router.push(`/businesses/${encodeURIComponent(businessId)}`); // the error shows there
    } finally {
      setStarting(false);
    }
  }

  const groups = groupByDay((data ?? []).slice(0, SHOWN), (s) => s.last_active_at);

  return (
    <SidebarGroup className="group-data-[collapsible=icon]:hidden">
      <SidebarGroupLabel className="text-[0.6875rem] uppercase tracking-[0.1em]">
        This business
      </SidebarGroupLabel>
      <SidebarGroupContent>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton onClick={() => void startNew()} disabled={starting} className="h-9 font-medium">
              <PlusIcon aria-hidden="true" />
              <span>{starting ? "Starting..." : "New session"}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild isActive={pathname === `/businesses/${businessId}`} className="h-9">
              <Link href={`/businesses/${encodeURIComponent(businessId)}`}>
                <span>Business overview</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {groups.map((group) => (
          <div key={group.day} className="mt-3">
            <p className="px-2 pb-1 text-xs text-muted-foreground">{group.day}</p>
            <SidebarMenu>
              {group.items.map((session) => {
                const href = `/sessions/${encodeURIComponent(session.chat_id)}`;
                const active = pathname === `/sessions/${session.chat_id}`;
                return (
                  <SidebarMenuItem key={session.chat_id}>
                    <SidebarMenuButton asChild isActive={active}
                      className="h-8 border-l-2 border-transparent data-[active=true]:border-foreground">
                      <Link href={href} aria-current={active ? "page" : undefined}>
                        <span className="truncate">{session.title}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </div>
        ))}
      </SidebarGroupContent>
    </SidebarGroup>
  );
}
