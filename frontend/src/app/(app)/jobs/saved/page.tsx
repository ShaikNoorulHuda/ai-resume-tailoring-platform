import { JobsTabs } from "@/components/jobs/JobsTabs";
import { SavedJobsList } from "@/components/jobs/SavedJobsList";
import { serverGet } from "@/lib/api";
import type { JobSummary } from "@/lib/types";

export default async function SavedJobsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const filterParam = Array.isArray(sp.filter) ? sp.filter[0] : sp.filter;
  const isApplied = filterParam === "applied";

  const { body } = await serverGet<JobSummary[]>(`/api/jobs/saved${isApplied ? "?filter=applied" : ""}`);
  const jobs = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">{isApplied ? "Applied Jobs" : "Saved Jobs"}</h1>
      <JobsTabs />
      <SavedJobsList initialJobs={jobs} filter={isApplied ? "applied" : undefined} />
    </main>
  );
}
