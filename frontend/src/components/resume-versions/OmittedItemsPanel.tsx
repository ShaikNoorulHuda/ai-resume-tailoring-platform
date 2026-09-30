"use client";

import { Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { OmittedItem } from "@/lib/types";

const GROUPS: { label: string; kinds: OmittedItem["kind"][] }[] = [
  { label: "Projects", kinds: ["project"] },
  { label: "Work experience", kinds: ["experience"] },
  { label: "Bullets", kinds: ["experience_bullet", "project_bullet"] },
  { label: "Skills & keywords", kinds: ["skill", "key_skill"] },
  { label: "Certifications & achievements", kinds: ["certification", "achievement"] },
];

export function reasonText(item: OmittedItem): string {
  switch (item.reason) {
    case "low_match":
      return `Low match — ${item.detail}`;
    case "fit":
      return "Dropped to fit 2 pages";
    case "removed_by_you":
      return "Removed by you";
    default:
      return item.detail.charAt(0).toUpperCase() + item.detail.slice(1);
  }
}

export function OmittedItemsPanel({
  items, projectTitles, onAddBack, onSwap,
}: {
  items: OmittedItem[];
  projectTitles: string[];
  onAddBack: (item: OmittedItem) => void;
  onSwap: (keptIndex: number, item: OmittedItem) => void;
}) {
  if (!items.length) return <p className="text-sm text-muted-foreground">Nothing was left out of this version.</p>;
  return (
    <div className="flex flex-col gap-5">
      {GROUPS.map(({ label, kinds }) => {
        const group = items.filter((i) => kinds.includes(i.kind));
        if (!group.length) return null;
        return (
          <div key={label} className="flex flex-col gap-2">
            <h3 className="text-sm font-medium">{label}</h3>
            <ul className="flex flex-col gap-2">
              {group.map((item) => (
                <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-dashed border-border/70 p-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm">{item.kind.endsWith("_bullet") ? item.content : item.title}</p>
                    {item.parent && <p className="text-xs text-muted-foreground">in {item.parent.title}</p>}
                    <p className="text-xs text-muted-foreground">{reasonText(item)}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {item.kind === "project" && projectTitles.length > 0 && (
                      <select
                        aria-label={`Swap ${item.title} with`}
                        defaultValue=""
                        onChange={(e) => e.target.value !== "" && onSwap(Number(e.target.value), item)}
                        className="h-8 rounded-md border border-border bg-background px-2 text-xs"
                      >
                        <option value="" disabled>Swap with…</option>
                        {projectTitles.map((t, i) => (
                          <option key={`${t}-${i}`} value={i}>{t}</option>
                        ))}
                      </select>
                    )}
                    <Button variant="outline" size="sm" aria-label={`Add back ${item.title}`} onClick={() => onAddBack(item)}>
                      <Plus className="h-4 w-4" /> Add back
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
