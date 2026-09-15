"use client";

import { useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobState, JobSummary } from "@/lib/types";

export function SavedJobsList({
  initialJobs,
  filter,
}: {
  initialJobs: JobSummary[];
  /** "applied" renders the Applied tab's set (every job with a non-null
   * application_status, from GET /saved?filter=applied -- see
   * backend/app/core/job_state.py's list_applied) instead of the plain
   * Saved-tab set. Only changes copy/removal rules below; the jobs array
   * itself already came pre-scoped from the server. */
  filter?: "applied";
}) {
  const [jobs, setJobs] = useState(initialJobs);
  const isApplied = filter === "applied";

  function handleStateChange(jobId: string, next: JobState) {
    if (isApplied) {
      // Cards here are scoped by application_status, not by `state` --
      // saving/hiding one doesn't change whether it belongs on this list.
      return;
    }
    // Every card here started "saved" — anything other than staying
    // "saved" (hiding it, or un-saving it back to neutral) means it no
    // longer belongs on this list.
    if (next !== "saved") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  if (jobs.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        {isApplied
          ? "Jobs you've applied to will show up here."
          : "Save jobs here so you can come back to them later."}
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex justify-end">
        <ExportButton jobIds={jobs.map((job) => job.id)} />
      </div>
      <div className="flex flex-col gap-3">
        {jobs.map((job) => (
          <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
        ))}
      </div>
    </div>
  );
}
