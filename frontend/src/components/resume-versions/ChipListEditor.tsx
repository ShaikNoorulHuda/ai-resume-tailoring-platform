"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fieldDomId, removeItem } from "@/lib/versionProfile";

export function ChipListEditor({
  items, onChange, idPrefix, label, placeholder,
}: { items: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string; placeholder?: string }) {
  const [draft, setDraft] = useState("");

  function add() {
    const value = draft.trim();
    if (!value || items.some((i) => i.toLowerCase() === value.toLowerCase())) {
      setDraft("");
      return;
    }
    onChange([...items, value]);
    setDraft("");
  }

  return (
    <div className="flex flex-col gap-2">
      <ul className="flex flex-wrap gap-1.5" aria-label={label}>
        {items.map((item, i) => (
          <li key={`${item}-${i}`} id={fieldDomId(`${idPrefix}[${i}]`)} tabIndex={-1}
            className="inline-flex items-center gap-1 rounded-full border border-border/60 py-0.5 pl-2.5 pr-1 text-xs focus-visible:outline-2 focus-visible:outline-primary">
            {item}
            <button type="button" aria-label={`Remove ${item}`} onClick={() => onChange(removeItem(items, i))}
              className="rounded-full p-0.5 text-muted-foreground hover:text-destructive focus-visible:outline-2 focus-visible:outline-primary">
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <Input
          aria-label={`Add to ${label}`}
          placeholder={placeholder ?? "Add and press Enter"}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          className="h-8 max-w-xs text-sm"
        />
        <Button variant="outline" size="sm" onClick={add}>
          <Plus className="h-4 w-4" aria-hidden="true" /> Add
        </Button>
      </div>
    </div>
  );
}
