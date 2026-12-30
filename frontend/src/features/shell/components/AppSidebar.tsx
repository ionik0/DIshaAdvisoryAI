"use client";

// The left menu (shadcn sidebar block). It folds down to icons on wide screens and slides in as a
// sheet on phones. The link of the page you are on is marked as active.

import {
  BriefcaseBusinessIcon,
  CreditCardIcon,
  GaugeIcon,
  HouseIcon,
  type LucideIcon,
  MessagesSquareIcon,
  PhoneIcon,
  UserRoundIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { SessionsNav } from "@/features/sessions";

import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/shared/ui/sidebar";

type NavLink = {
  href: string;
  label: string;
  icon: LucideIcon;
  alsoActiveOn?: string; // a session page belongs to Businesses
  exact?: boolean; // active only on this exact path, not on pages under it
};

const WORKSPACE: NavLink[] = [
  { href: "/", label: "Home", icon: HouseIcon },
  { href: "/businesses", label: "Businesses", icon: BriefcaseBusinessIcon, alsoActiveOn: "/sessions/" },
  { href: "/sessions", label: "All sessions", icon: MessagesSquareIcon, exact: true },
  { href: "/plans", label: "Plans", icon: CreditCardIcon },
  { href: "/usage", label: "My usage", icon: GaugeIcon },
  { href: "/call", label: "Personalised Call", icon: PhoneIcon },
];

const ACCOUNT: NavLink[] = [{ href: "/account", label: "Account", icon: UserRoundIcon }];

function isActive(pathname: string, link: NavLink): boolean {
  if (link.href === "/" || link.exact) return pathname === link.href;
  if (pathname === link.href || pathname.startsWith(`${link.href}/`)) return true;
  return link.alsoActiveOn !== undefined && pathname.startsWith(link.alsoActiveOn);
}

function NavGroup({ label, links, pathname }: {
  label: string;
  links: NavLink[];
  pathname: string;
}) {
  return (
    <SidebarGroup>
      <SidebarGroupLabel className="text-[0.6875rem] uppercase tracking-[0.1em]">
        {label}
      </SidebarGroupLabel>
      <SidebarGroupContent>
        <SidebarMenu>
          {links.map((link) => {
            const active = isActive(pathname, link);
            const Icon = link.icon; // JSX needs a capitalised name for a component
            return (
              <SidebarMenuItem key={link.href}>
                <SidebarMenuButton
                  asChild
                  isActive={active}
                  tooltip={link.label}
                  className="h-9 border-l-2 border-transparent transition-colors duration-200 data-[active=true]:border-foreground data-[active=true]:font-medium"
                >
                  <Link href={link.href} aria-current={active ? "page" : undefined}>
                    <Icon aria-hidden="true" />
                    <span>{link.label}</span>
                  </Link>
                </SidebarMenuButton>
              </SidebarMenuItem>
            );
          })}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  );
}

export function AppSidebar() {
  const pathname = usePathname();

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="border-b border-sidebar-border">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild size="lg" tooltip="Disha AI">
              <Link href="/">
                <span
                  aria-hidden="true"
                  className="flex aspect-square size-8 items-center justify-center bg-sidebar-primary text-sm font-medium text-sidebar-primary-foreground"
                >
                  D
                </span>
                <span className="grid leading-tight">
                  <span className="font-medium">Disha AI</span>
                  <span className="text-[0.6875rem] uppercase tracking-[0.1em] text-muted-foreground">
                    Boardroom
                  </span>
                </span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <NavGroup label="Workspace" links={WORKSPACE} pathname={pathname} />
        <SessionsNav />
        <NavGroup label="Settings" links={ACCOUNT} pathname={pathname} />
      </SidebarContent>
      <SidebarRail />
    </Sidebar>
  );
}
