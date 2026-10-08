"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { BulkTailorBar } from "@/components/jobs/BulkTailorBar";
import { JobCard } from "@/components/jobs/JobCard";
import { pollBulkOperation, startAnalyzeBatch } from "@/lib/importFetch";
import type { ImportBatch, JobSummary } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;

export function ImportBatchDetail({ batch, initialJobs }: { batch: ImportBatch; initialJobs: JobSummary[] }) {
  const router = useRouter();
  const [status, setStatus] = useState(batch.status);
  const [progress, setProgress] = useState<{ processed_count: number; failed_count: number; total: number } | null>(null);
  // `jobs` is never mutated locally -- read straight from the prop rather
  // than mirroring it into its own state. Analysis runs in the background
  // (BackgroundTasks), so the jobs this component first rendered with have
  // no `analysis`/`priority` yet; once polling sees status "done" below,
  // router.refresh() re-runs the server component with fresh initialJobs,
  // which this render picks up automatically -- without that refresh call,
  // the priority badges Task 15 added would never appear until an
  // unrelated full page reload.
  const jobs = initialJobs;
  const [selected, setSelected] = useState<string[]>([]);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const selectAllRef = useRef<HTMLInputElement>(null);
  const allSelected = jobs.length > 0 && selected.length === jobs.length;

  // "Some but not all" has no HTML attribute, only the DOM property.
  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = selected.length > 0 && !allSelected;
  }, [selected, allSelected]);

  function toggleSelected(jobId: string, checked: boolean) {
    setSelected((current) => (checked ? [...current, jobId] : current.filter((id) => id !== jobId)));
  }

  // Polling must stop if this component unmounts mid-run (navigating away
  // from the batch-detail page) -- otherwise the interval keeps firing
  // fetches and calling setState against an unmounted component.
  useEffect(() => {
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
    };
  }, []);

  async function handleAnalyzeAll() {
    const { data } = await startAnalyzeBatch(batch.id);
    if (!data) return;
    setStatus("analyzing");
    setProgress({ processed_count: data.processed_count, failed_count: data.failed_count, total: data.total });

    const interval = setInterval(async () => {
      const { data: op } = await pollBulkOperation(data.id);
      if (!op) return;
      setProgress({ processed_count: op.processed_count, failed_count: op.failed_count, total: op.total });
      if (op.status === "done") {
        clearInterval(interval);
        setStatus("done");
        router.refresh();
      }
    }, POLL_INTERVAL_MS);
    intervalRef.current = interval;
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-xl font-semibold">{batch.original_filename}</h1>
        {status !== "analyzing" && (
          <Button onClick={handleAnalyzeAll}>{status === "done" ? "Re-analyze All" : "Analyze All"}</Button>
        )}
      </div>

      {status === "analyzing" && progress && (
        <div className="flex flex-col gap-1">
          <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-primary transition-[width]"
              style={{ width: `${progress.total ? (progress.processed_count / progress.total) * 100 : 0}%` }}
            />
          </div>
          <p className="text-xs text-muted-foreground">
            Analyzing {progress.total} jobs — {progress.processed_count} completed, {progress.failed_count} failed
          </p>
        </div>
      )}

      {jobs.length > 0 && (
        <label className="flex w-fit items-center gap-3 text-sm">
          <input
            ref={selectAllRef}
            type="checkbox"
            className="size-4"
            checked={allSelected}
            onChange={(e) => setSelected(e.target.checked ? jobs.map((job) => job.id) : [])}
          />
          Select all {jobs.length} jobs
        </label>
      )}

      <BulkTailorBar selectedIds={selected} />

      <div className="flex flex-col gap-3">
        {jobs.map((job) => (
          <div key={job.id} className="flex items-start gap-3">
            <input
              type="checkbox"
              className="mt-4 size-4 shrink-0"
              checked={selected.includes(job.id)}
              onChange={(e) => toggleSelected(job.id, e.target.checked)}
              aria-label={`Select ${job.title} for bulk tailoring`}
            />
            <div className="flex-1">
              <JobCard job={job} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
