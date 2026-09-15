"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

export function OriginalJdDialog({ importRaw }: { importRaw: Record<string, string | null> | null }) {
  const [open, setOpen] = useState(false);
  if (!importRaw) return null;

  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        View Original JD
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[85vh] w-[calc(100%-2rem)] max-w-lg overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Original imported data</DialogTitle>
          </DialogHeader>
          <p className="mb-2 text-xs text-muted-foreground">
            Exactly as uploaded — never merged with the normalized fields shown elsewhere.
          </p>
          <div className="flex flex-col gap-2 text-sm">
            {/* React text interpolation escapes this by default -- no dangerouslySetInnerHTML anywhere in this
                component, which is the whole XSS defense for untrusted imported text (see Task 16's frontend test). */}
            {Object.entries(importRaw).map(
              ([key, value]) =>
                value && (
                  <div key={key}>
                    <p className="text-xs font-medium uppercase text-muted-foreground">
                      {key.replace("original_", "")}
                    </p>
                    <p className="whitespace-pre-wrap">{value}</p>
                  </div>
                )
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
