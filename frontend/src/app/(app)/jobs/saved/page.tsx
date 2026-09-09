import { SavedJobsList } from "@/components/jobs/SavedJobsList";
import { serverGet } from "@/lib/api";
import type { JobSummary } from "@/lib/types";

export default async function SavedJobsPage() {
  const { body } = await serverGet<JobSummary[]>("/api/jobs/saved");
  const jobs = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Saved Jobs</h1>
      <SavedJobsList initialJobs={jobs} />
    </main>
  );
}
