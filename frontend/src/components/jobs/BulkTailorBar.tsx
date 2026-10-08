"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { pollBulkOperation } from "@/lib/importFetch";
import type { BulkOperation } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;

/** Starts a bulk tailor run for the selected jobs and follows it to the
 * end: the run takes about a minute per resume on a local model, so the
 * bar shows how many are done instead of sending the user elsewhere. */
export function BulkTailorBar({ selectedIds }: { selectedIds: string[] }) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [op, setOp] = useState<BulkOperation | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Stop polling if the page unmounts mid-run; the run itself carries on server-side.
  useEffect(() => () => {
    if (intervalRef.current) clearInterval(intervalRef.current);
  }, []);

  function follow(opId: string) {
    if (intervalRef.current) clearInterval(intervalRef.current);
    intervalRef.current = setInterval(async () => {
      const { data } = await pollBulkOperation(opId);
      if (!data) return;
      setOp(data);
      if (data.status === "done" && intervalRef.current) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    }, POLL_INTERVAL_MS);
  }

  async function handleGenerate() {
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/jobs/tailor-bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: selectedIds }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data) {
        setError(body?.error?.message ?? "Couldn't start tailoring — try again");
        return;
      }
      setOp(body.data);
      follow(body.data.id);
    } catch {
      setError("Couldn't reach the server — try again");
    } finally {
      setSubmitting(false);
    }
  }

  const running = op?.status === "running";
  if (selectedIds.length === 0 && !op && !error) return null;

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border/60 bg-muted/30 px-4 py-2">
      <div className="flex flex-wrap items-center gap-3">
        {selectedIds.length > 0 && <span className="text-sm">{selectedIds.length} selected</span>}
        {selectedIds.length > 0 && (
          <Button size="sm" onClick={handleGenerate} disabled={submitting || running}>
            {submitting ? "Starting…" : "Generate tailored resumes"}
          </Button>
        )}
        {error && <span role="alert" className="text-sm text-destructive">{error}</span>}
      </div>

      {op && (
        <div className="flex flex-col gap-1">
          {running && (
            <div
              role="progressbar"
              aria-label="Tailoring progress"
              aria-valuemin={0}
              aria-valuemax={op.total}
              aria-valuenow={op.processed_count + op.failed_count}
              className="h-2 w-full overflow-hidden rounded-full bg-muted"
            >
              <div
                className="h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none"
                style={{ width: `${op.total ? ((op.processed_count + op.failed_count) / op.total) * 100 : 0}%` }}
              />
            </div>
          )}
          <p role="status" className="text-xs tabular-nums text-muted-foreground">
            {running ? (
              <>
                Tailoring {op.total} resumes — {op.processed_count + op.failed_count} of {op.total} done
                {op.failed_count > 0 && `, ${op.failed_count} failed`}. About a minute each; it keeps going if you leave this page.
              </>
            ) : (
              <>
                {op.processed_count} {op.processed_count === 1 ? "resume" : "resumes"} ready
                {op.failed_count > 0 && `, ${op.failed_count} failed`}.{" "}
                <Link href="/tailor" className="text-primary hover:underline">See tailored resumes</Link>
              </>
            )}
          </p>
        </div>
      )}
    </div>
  );
}
