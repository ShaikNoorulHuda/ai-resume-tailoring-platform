"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const TABS = [
  { label: "Users", href: "/admin" },
  { label: "Providers", href: "/admin/providers" },
  { label: "Overview", href: "/admin/overview" },
  { label: "Analytics", href: "/admin/analytics" },
  { label: "Audit Logs", href: "/admin/audit-log" },
];

export function AdminNav() {
  const pathname = usePathname();
  return (
    <nav className="mb-8 flex gap-1 border-b border-border/60">
      {TABS.map((tab) => (
        <Link
          key={tab.href}
          href={tab.href}
          className={cn(
            "border-b-2 border-transparent px-3 py-2 text-sm text-muted-foreground transition-colors hover:text-foreground",
            pathname === tab.href && "border-primary font-medium text-foreground"
          )}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}
