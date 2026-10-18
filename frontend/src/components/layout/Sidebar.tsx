"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Dialog as DialogPrimitive } from "radix-ui";
import {
  Bookmark,
  Briefcase,
  ClipboardList,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Route,
  Search,
  Settings,
  ShieldCheck,
  User as UserIcon,
  Wand2,
  type LucideIcon,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type { User } from "@/lib/types";

type NavItem = { label: string; href: string; enabled: boolean; icon: LucideIcon };

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", enabled: true, icon: LayoutDashboard },
  { label: "My Resume", href: "/resume", enabled: true, icon: FileText },
  { label: "Career Profile", href: "/profile", enabled: true, icon: UserIcon },
  { label: "Job Descriptions", href: "/job-descriptions", enabled: true, icon: ClipboardList },
  { label: "Find Jobs", href: "/jobs", enabled: true, icon: Search },
  { label: "Saved Jobs", href: "/jobs/saved", enabled: true, icon: Bookmark },
  { label: "Applications", href: "/jobs/saved?filter=applied", enabled: true, icon: Briefcase },
  { label: "Skill Planner", href: "/skill-planner", enabled: true, icon: Route },
  { label: "Resume Tailor", href: "/tailor", enabled: true, icon: Wand2 },
  { label: "Search History", href: "/search-history", enabled: true, icon: History },
  { label: "Settings", href: "/settings", enabled: true, icon: Settings },
];

/**
 * The actual nav content (user header, links, admin link, sign out) —
 * shared verbatim between the persistent desktop <aside> and the mobile
 * drawer's panel so the two never drift apart. `onNavigate` closes the
 * mobile drawer when a link is tapped; it's undefined (a no-op) on desktop
 * where there's no drawer to close.
 */
function isActive(pathname: string, searchParams: URLSearchParams, href: string): boolean {
  const [itemPath, itemQuery] = href.split("?");
  if (pathname !== itemPath) return false;
  return new URLSearchParams(itemQuery ?? "").get("filter") === searchParams.get("filter");
}

function SidebarContent({ user, onNavigate }: { user: User; onNavigate?: () => void }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
      router.refresh();
    }
  }

  const initial = user.full_name.trim().charAt(0).toUpperCase() || "?";

  return (
    <TooltipProvider delayDuration={200}>
      <div className="mb-6 flex items-center gap-3 rounded-lg px-2 py-2">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground">
          {initial}
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium">{user.full_name}</p>
          <p className="truncate text-xs text-muted-foreground">{user.email}</p>
        </div>
      </div>
      <nav className="flex flex-col gap-0.5">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = isActive(pathname, searchParams, item.href);
          return item.enabled ? (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              className={cn(
                "relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-foreground/80 transition-colors hover:bg-muted hover:text-foreground",
                active && "bg-primary/10 font-medium text-primary hover:bg-primary/10 hover:text-primary"
              )}
            >
              {active && (
                <span className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-primary" aria-hidden="true" />
              )}
              <Icon className="size-4 shrink-0" />
              {item.label}
            </Link>
          ) : (
            <Tooltip key={item.href}>
              <TooltipTrigger asChild>
                <span className="flex cursor-not-allowed items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-muted-foreground/50">
                  <Icon className="size-4 shrink-0" />
                  {item.label}
                </span>
              </TooltipTrigger>
              <TooltipContent side="right">Coming soon</TooltipContent>
            </Tooltip>
          );
        })}
      </nav>
      {user.role === "ADMIN" && (
        <Link
          href="/admin"
          onClick={onNavigate}
          className="mt-4 flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-foreground/80 transition-colors hover:bg-muted hover:text-foreground"
        >
          <ShieldCheck className="size-4 shrink-0" />
          Admin Portal
        </Link>
      )}
      <Button
        variant="ghost"
        size="sm"
        onClick={handleLogout}
        disabled={loggingOut}
        className="mt-auto justify-start gap-2.5 px-3 text-foreground/80"
      >
        <LogOut className="size-4 shrink-0" />
        {loggingOut ? "Signing out..." : "Sign out"}
      </Button>
    </TooltipProvider>
  );
}

/** Persistent desktop sidebar — unchanged from before the mobile fix,
 * just gated to md and up. Below md it's `display:none` (`hidden`), not
 * removed from the tree, so it costs nothing extra to keep mounted. */
export function Sidebar({ user }: { user: User }) {
  return (
    <aside className="hidden w-64 shrink-0 flex-col border-r border-border/60 bg-sidebar p-3 md:flex">
      <SidebarContent user={user} />
    </aside>
  );
}

/** Mobile-only top bar + slide-in drawer, shown below md in place of the
 * fixed 256px sidebar the P1 mobile audit flagged. The drawer reuses
 * <SidebarContent> so mobile navigation can never drift from desktop's. */
export function MobileTopBar({ user }: { user: User }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="flex items-center gap-3 border-b border-border/60 bg-sidebar px-4 py-3 md:hidden">
      <Button
        variant="ghost"
        size="icon"
        aria-label="Open navigation menu"
        onClick={() => setOpen(true)}
      >
        <Menu className="size-5" />
      </Button>
      <span className="text-sm font-semibold">AI Career Intelligence</span>

      <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/50 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />
          <DialogPrimitive.Content
            className="fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col overflow-y-auto border-r border-border/60 bg-sidebar p-3 shadow-lg outline-none data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:slide-out-to-left data-[state=open]:slide-in-from-left"
            aria-describedby={undefined}
          >
            <DialogPrimitive.Title className="sr-only">Navigation</DialogPrimitive.Title>
            <SidebarContent user={user} onNavigate={() => setOpen(false)} />
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </div>
  );
}
