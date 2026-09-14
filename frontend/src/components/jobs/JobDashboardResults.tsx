"use client";

import { useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobFilterState } from "@/lib/jobFilters";
import type { JobState, JobSummary } from "@/lib/types";

/**
 * Renders one server-fetched page of search results. Remote/hybrid/on-site
 * is a real backend filter now (sent as `remote_types` on the search
 * request via <JobFilters>, applied in app/core/job_search.py) — this
 * component no longer re-filters `initialJobs` itself; every job in
 * `initialJobs` already satisfies every active filter.
 */
export function JobDashboardResults({
  initialJobs,
  filters,
  totalResults,
}: {
  initialJobs: JobSummary[];
  filters: JobFilterState;
  totalResults: number;
}) {
  const [jobs, setJobs] = useState(initialJobs);

  function handleStateChange(jobId: string, next: JobState) {
    if (next === "hidden") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {totalResults.toLocaleString()} {totalResults === 1 ? "job" : "jobs"} found
        </p>
        <ExportButton jobIds={jobs.map((job) => job.id)} searchCriteria={filters} />
      </div>

      {jobs.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No jobs matched your current filters. Try expanding your location or salary range.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {jobs.map((job) => (
            <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
          ))}
        </div>
      )}
    </div>
  );
}
