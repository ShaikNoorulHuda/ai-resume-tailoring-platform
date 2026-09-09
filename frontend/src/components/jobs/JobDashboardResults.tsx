"use client";

import { useMemo, useState } from "react";

import { ExportButton } from "@/components/jobs/ExportButton";
import { JobCard } from "@/components/jobs/JobCard";
import type { JobFilterState } from "@/lib/jobFilters";
import type { JobState, JobSummary } from "@/lib/types";

const REMOTE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "all", label: "All" },
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "on_site", label: "On-site" },
];

/**
 * Owns two independent pieces of client state on top of the server-fetched
 * page: the remote-type filter (client-side only, applied to the
 * already-fetched jobs, per the design doc — no re-fetch) and the job list
 * itself (mutated locally when a card is hidden, so it disappears from
 * view without a full page reload; the exclusion also happens server-side
 * on the *next* real search).
 */
export function JobDashboardResults({ initialJobs, filters }: { initialJobs: JobSummary[]; filters: JobFilterState }) {
  const [jobs, setJobs] = useState(initialJobs);
  const [remoteFilter, setRemoteFilter] = useState("all");

  const visible = useMemo(
    () => (remoteFilter === "all" ? jobs : jobs.filter((job) => job.remote_type === remoteFilter)),
    [jobs, remoteFilter]
  );

  // `filters` (JobFilterState) never carries remote_type -- it's this
  // component's own client-side-only state, applied to `jobs` above
  // rather than sent to the search backend. Thread it into what's sent
  // as search_criteria so the exported Search Criteria sheet reflects the
  // filter that actually produced `visible`.
  const searchCriteria = remoteFilter === "all" ? filters : { ...filters, remote_type: remoteFilter };

  function handleStateChange(jobId: string, next: JobState) {
    if (next === "hidden") {
      setJobs((current) => current.filter((job) => job.id !== jobId));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted-foreground">Remote:</span>
          {REMOTE_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setRemoteFilter(option.value)}
              className={`rounded-full border px-3 py-1 text-xs transition-colors ${
                remoteFilter === option.value
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border/60 text-muted-foreground hover:bg-muted"
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
        <ExportButton jobIds={visible.map((job) => job.id)} searchCriteria={searchCriteria} />
      </div>

      {visible.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No jobs matched your current filters. Try expanding your location or salary range.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {visible.map((job) => (
            <JobCard key={job.id} job={job} onStateChange={(next) => handleStateChange(job.id, next)} />
          ))}
        </div>
      )}
    </div>
  );
}
