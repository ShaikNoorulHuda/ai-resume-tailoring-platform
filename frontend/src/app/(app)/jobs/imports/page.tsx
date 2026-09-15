"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { ColumnMappingForm } from "@/components/imports/ColumnMappingForm";
import { ImportBatchList } from "@/components/imports/ImportBatchList";
import { ImportUpload } from "@/components/imports/ImportUpload";
import { JobsTabs } from "@/components/jobs/JobsTabs";
import { listImportBatches } from "@/lib/importFetch";
import type { ImportBatch, ImportPreview } from "@/lib/types";

export default function JobImportsPage() {
  const router = useRouter();
  const [batches, setBatches] = useState<ImportBatch[]>([]);
  const [pending, setPending] = useState<{ file: File; preview: ImportPreview } | null>(null);

  useEffect(() => {
    listImportBatches().then(({ data }) => setBatches(data ?? []));
  }, []);

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6 sm:py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">Imported Jobs</h1>
      <JobsTabs />

      {pending ? (
        <ColumnMappingForm
          file={pending.file}
          preview={pending.preview}
          onImported={(batch) => router.push(`/jobs/imports/${batch.id}`)}
        />
      ) : (
        <ImportUpload onPreview={(file, preview) => setPending({ file, preview })} />
      )}

      <h2 className="mb-4 mt-10 text-lg font-semibold">My Imports</h2>
      <ImportBatchList batches={batches} />
    </main>
  );
}
