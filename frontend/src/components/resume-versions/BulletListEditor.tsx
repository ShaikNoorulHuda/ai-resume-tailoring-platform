"use client";

import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { fieldDomId, moveItem, removeItem } from "@/lib/versionProfile";

export function BulletListEditor({
  bullets, onChange, idPrefix, label,
}: { bullets: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string }) {
  return (
    <div className="flex flex-col gap-2" role="group" aria-label={`${label} bullets`}>
      {bullets.map((bullet, i) => (
        <div key={i} className="flex items-start gap-1.5">
          <textarea
            id={fieldDomId(`${idPrefix}.bullets[${i}]`)}
            aria-label={`${label} bullet ${i + 1}`}
            className="min-h-14 flex-1 field-sizing-content rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-primary"
            value={bullet}
            onChange={(e) => onChange(bullets.map((b, j) => (j === i ? e.target.value : b)))}
          />
          <div className="flex flex-col">
            <Button variant="ghost" size="icon" aria-label={`Move bullet ${i + 1} up`} disabled={i === 0}
              onClick={() => onChange(moveItem(bullets, i, -1))}>
              <ArrowUp className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button variant="ghost" size="icon" aria-label={`Move bullet ${i + 1} down`} disabled={i === bullets.length - 1}
              onClick={() => onChange(moveItem(bullets, i, 1))}>
              <ArrowDown className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
          <Button variant="ghost" size="icon" className="text-destructive" aria-label={`Delete bullet ${i + 1}`}
            onClick={() => onChange(removeItem(bullets, i))}>
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      ))}
      <Button variant="outline" size="sm" className="w-fit" onClick={() => onChange([...bullets, ""])}>
        <Plus className="h-4 w-4" aria-hidden="true" /> Add bullet
      </Button>
    </div>
  );
}
