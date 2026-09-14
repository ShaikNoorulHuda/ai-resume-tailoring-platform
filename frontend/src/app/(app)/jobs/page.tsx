import { JobDashboardResults } from "@/components/jobs/JobDashboardResults";
import { JobFilters } from "@/components/jobs/JobFilters";
import { serverGet } from "@/lib/api";
import { jobFiltersToQueryString, parseJobFilters } from "@/lib/jobFilters";
import type { JobSearchResponse } from "@/lib/types";

export default async function JobsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filters = parseJobFilters(sp);
  const qs = jobFiltersToQueryString(filters);
  const { body } = await serverGet<JobSearchResponse>(`/api/jobs/search${qs ? `?${qs}` : ""}`);
  const jobs = body.data?.jobs ?? [];
  const totalResults = body.data?.total_results ?? 0;

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">Find Jobs</h1>
      <JobFilters key={qs} initialFilters={filters} />
      <div className="mt-8">
        <JobDashboardResults key={qs} initialJobs={jobs} filters={filters} totalResults={totalResults} />
      </div>
    </main>
  );
}
