"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type { User } from "@/lib/types";

type NavItem = { label: string; href: string; enabled: boolean };

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", enabled: true },
  { label: "My Resume", href: "/resume", enabled: false },
  { label: "Career Profile", href: "/profile", enabled: true },
  { label: "Find Jobs", href: "/jobs", enabled: false },
  { label: "Saved Jobs", href: "/saved-jobs", enabled: false },
  { label: "Applications", href: "/applications", enabled: false },
  { label: "Resume Tailor", href: "/tailor", enabled: false },
  { label: "Search History", href: "/search-history", enabled: false },
  { label: "Settings", href: "/settings", enabled: true },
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

  return (
    <TooltipProvider delayDuration={200}>
      <aside className="flex w-64 flex-col border-r border-border/60 p-4">
        <div className="mb-6 px-2">
          <p className="text-sm font-medium">{user.full_name}</p>
          <p className="text-xs text-muted-foreground">{user.email}</p>
        </div>
        <nav className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) =>
            item.enabled ? (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "rounded-md px-3 py-2 text-sm hover:bg-muted",
                  pathname === item.href && "bg-muted font-medium"
                )}
              >
                {item.label}
              </Link>
            ) : (
              <Tooltip key={item.href}>
                <TooltipTrigger asChild>
                  <span className="cursor-not-allowed rounded-md px-3 py-2 text-sm text-muted-foreground/50">
                    {item.label}
                  </span>
                </TooltipTrigger>
                <TooltipContent side="right">Coming soon</TooltipContent>
              </Tooltip>
            )
          )}
        </nav>
        {user.role === "ADMIN" && (
          <Link href="/admin" className="mt-6 rounded-md px-3 py-2 text-sm hover:bg-muted">
            Admin Portal
          </Link>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={handleLogout}
          disabled={loggingOut}
          className="mt-auto justify-start"
        >
          {loggingOut ? "Signing out..." : "Sign out"}
        </Button>
      </aside>
    </TooltipProvider>
  );
}
