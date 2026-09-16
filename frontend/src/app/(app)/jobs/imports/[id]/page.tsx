import { notFound } from "next/navigation";

import { ImportBatchDetail } from "@/components/imports/ImportBatchDetail";
import { serverGet } from "@/lib/api";
import type { ImportBatchDetailResponse } from "@/lib/types";

export default async function ImportBatchDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  // One call gets both the batch and its (collapsed/hidden-filtered/
  // priority-scored) jobs -- GET /api/jobs/imports/{id} isn't rate-limited,
  // unlike GET /api/jobs/search, which this page used to also call.
  const { status, body } = await serverGet<ImportBatchDetailResponse>(`/api/jobs/imports/${id}`);
  if (status === 404 || !body.data) notFound();

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <ImportBatchDetail batch={body.data} initialJobs={body.data.jobs} />
    </main>
  );
}
