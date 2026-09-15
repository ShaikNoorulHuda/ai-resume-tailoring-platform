"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";

import { cn } from "@/lib/utils";

const TABS = [
  { label: "Recommended", href: "/jobs?sort=priority" },
  { label: "Search", href: "/jobs" },
  { label: "Imported", href: "/jobs/imports" },
  { label: "Saved", href: "/jobs/saved" },
  { label: "Applied", href: "/jobs/saved?filter=applied" },
];

function isActive(pathname: string, search: string, tab: { href: string }): boolean {
  const [tabPath, tabQuery] = tab.href.split("?");
  if (pathname !== tabPath) return false;
  const tabSort = new URLSearchParams(tabQuery ?? "").get("sort");
  const tabFilter = new URLSearchParams(tabQuery ?? "").get("filter");
  const currentSort = search ? new URLSearchParams(search).get("sort") : null;
  const currentFilter = search ? new URLSearchParams(search).get("filter") : null;
  return (tabSort ?? null) === currentSort && (tabFilter ?? null) === currentFilter;
}

export function JobsTabs() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const search = searchParams.toString();

  return (
    <nav className="mb-8 overflow-x-auto border-b border-border/60">
      <div className="flex w-max gap-1">
        {TABS.map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            className={cn(
              "shrink-0 border-b-2 border-transparent px-3 py-2 text-sm whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground",
              isActive(pathname, search, tab) && "border-primary font-medium text-foreground"
            )}
          >
            {tab.label}
          </Link>
        ))}
      </div>
    </nav>
  );
}
