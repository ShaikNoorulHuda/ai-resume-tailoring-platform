"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";

export function BulkTailorBar({ selectedIds }: { selectedIds: string[] }) {
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  async function handleGenerate() {
    setSubmitting(true);
    setResult(null);
    try {
      const res = await fetch("/api/jobs/tailor-bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: selectedIds }),
      });
      const body = await res.json();
      if (!res.ok) {
        setResult(body?.error?.message ?? "Couldn't start tailoring");
        return;
      }
      setResult(`Tailoring ${body.data.total} resumes — check My Imports for progress.`);
    } finally {
      setSubmitting(false);
    }
  }

  if (selectedIds.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border/60 bg-muted/30 px-4 py-2">
      <span className="text-sm">{selectedIds.length} selected</span>
      <Button size="sm" onClick={handleGenerate} disabled={submitting}>
        {submitting ? "Starting..." : "Generate Tailored Resumes"}
      </Button>
      {result && <span className="text-sm text-muted-foreground">{result}</span>}
    </div>
  );
}
