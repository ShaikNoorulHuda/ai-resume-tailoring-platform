import { JobDashboardResults } from "@/components/jobs/JobDashboardResults";
import { JobFilters } from "@/components/jobs/JobFilters";
import { JobsTabs } from "@/components/jobs/JobsTabs";
import { serverGet } from "@/lib/api";
import { jobFiltersToQueryString, parseJobFilters } from "@/lib/jobFilters";
import type { JobSearchResponse, JobSummary } from "@/lib/types";

// Deterministic band order, matching backend/app/core/application_priority.py's
// priority_for_score bands -- lowest number sorts first. A job with no
// priority (score never computed) sorts last, after every ranked job.
const PRIORITY_RANK: Record<string, number> = {
  "Apply First": 0,
  "Strong Match": 1,
  Consider: 2,
  Stretch: 3,
  "Low Match": 4,
};

function sortByPriority(jobs: JobSummary[]): JobSummary[] {
  return [...jobs].sort((a, b) => {
    const rankA = a.priority ? PRIORITY_RANK[a.priority] ?? 5 : 5;
    const rankB = b.priority ? PRIORITY_RANK[b.priority] ?? 5 : 5;
    return rankA - rankB;
  });
}

export default async function JobsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseJobFilters(sp);
  const qs = jobFiltersToQueryString(filters);
  const { body } = await serverGet<JobSearchResponse>(`/api/jobs/search${qs ? `?${qs}` : ""}`);
  const rawJobs = body.data?.jobs ?? [];
  const totalResults = body.data?.total_results ?? 0;

  // "Recommended" tab (JobsTabs -> /jobs?sort=priority) re-ranks today's
  // search results client-render-side by priority band -- no new backend
  // query param, same jobs/totalResults as the plain Search tab.
  const sortParam = Array.isArray(sp.sort) ? sp.sort[0] : sp.sort;
  const jobs = sortParam === "priority" ? sortByPriority(rawJobs) : rawJobs;

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">Find Jobs</h1>
      <JobsTabs />
      <JobFilters key={qs} initialFilters={filters} />
      <div className="mt-8">
        <JobDashboardResults key={qs} initialJobs={jobs} filters={filters} totalResults={totalResults} />
      </div>
    </main>
  );
}
