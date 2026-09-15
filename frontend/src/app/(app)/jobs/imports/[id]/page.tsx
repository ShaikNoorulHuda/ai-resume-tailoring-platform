import { notFound } from "next/navigation";

import { ImportBatchDetail } from "@/components/imports/ImportBatchDetail";
import { serverGet } from "@/lib/api";
import type { ImportBatch, JobSummary } from "@/lib/types";

export default async function ImportBatchDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<ImportBatch>(`/api/jobs/imports/${id}`);
  if (status === 404 || !body.data) notFound();

  // Reuses the existing job-search query pattern: filter by import_batch_id
  // (this task's addition to search_jobs' optional filters, in
  // backend/app/api/jobs.py) rather than a separate jobs-listing endpoint.
  const { body: jobsBody } = await serverGet<{ jobs: JobSummary[] }>(`/api/jobs/search?import_batch_id=${id}`);

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <ImportBatchDetail batch={body.data} initialJobs={jobsBody.data?.jobs ?? []} />
    </main>
  );
}
