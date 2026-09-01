"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import {
  Bookmark,
  Briefcase,
  ClipboardList,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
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
  { label: "Find Jobs", href: "/jobs", enabled: false, icon: Search },
  { label: "Saved Jobs", href: "/saved-jobs", enabled: false, icon: Bookmark },
  { label: "Applications", href: "/applications", enabled: false, icon: Briefcase },
  { label: "Resume Tailor", href: "/tailor", enabled: false, icon: Wand2 },
  { label: "Search History", href: "/search-history", enabled: false, icon: History },
  { label: "Settings", href: "/settings", enabled: true, icon: Settings },
];

export function Sidebar({ user }: { user: User }) {
  const pathname = usePathname();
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
      <aside className="flex w-64 flex-col border-r border-border/60 bg-sidebar p-3">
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
            const active = pathname === item.href;
            return item.enabled ? (
              <Link
                key={item.href}
                href={item.href}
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
      </aside>
    </TooltipProvider>
  );
}
