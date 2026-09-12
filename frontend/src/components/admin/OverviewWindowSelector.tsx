"use client";

import { useRouter } from "next/navigation";

export function OverviewWindowSelector({ window, basePath }: { window: number; basePath: string }) {
  const router = useRouter();
  return (
    <select
      value={window}
      onChange={(e) => router.push(`${basePath}?window=${e.target.value}`)}
      className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
    >
      <option value={7}>Last 7 days</option>
      <option value={30}>Last 30 days</option>
      <option value={90}>Last 90 days</option>
    </select>
  );
}
