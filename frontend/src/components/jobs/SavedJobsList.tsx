"use client";

import { useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobState, JobSummary } from "@/lib/types";

export function SavedJobsList({ initialJobs }: { initialJobs: JobSummary[] }) {
  const [jobs, setJobs] = useState(initialJobs);

  function handleStateChange(jobId: string, next: JobState) {
    // Every card here started "saved" — anything other than staying
    // "saved" (hiding it, or un-saving it back to neutral) means it no
    // longer belongs on this list.
    if (next !== "saved") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  if (jobs.length === 0) {
    return <p className="text-sm text-muted-foreground">Save jobs here so you can come back to them later.</p>;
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
