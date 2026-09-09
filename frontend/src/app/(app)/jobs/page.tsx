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

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Find Jobs</h1>
      <JobFilters key={qs} initialFilters={filters} />
      <div className="mt-8">
        <JobDashboardResults key={qs} initialJobs={jobs} filters={filters} />
      </div>
    </main>
  );
}
