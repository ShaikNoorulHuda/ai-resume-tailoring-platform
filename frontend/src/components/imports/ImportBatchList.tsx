"use client";

import Link from "next/link";

import { formatDate } from "@/lib/formatDate";
import type { ImportBatch } from "@/lib/types";

export function ImportBatchList({ batches }: { batches: ImportBatch[] }) {
  if (batches.length === 0) {
    return <p className="text-sm text-muted-foreground">No imports yet — upload a spreadsheet above to get started.</p>;
  }
  return (
    <ul className="flex flex-col gap-2">
      {batches.map((batch) => (
        <li key={batch.id}>
          <Link
            href={`/jobs/imports/${batch.id}`}
            className="flex flex-col gap-1 rounded-lg border border-border/60 px-4 py-3 hover:bg-muted sm:flex-row sm:items-center sm:justify-between"
          >
            <div>
              <p className="font-medium">{batch.original_filename}</p>
              <p className="text-xs text-muted-foreground">{formatDate(batch.uploaded_at)}</p>
            </div>
            <p className="text-sm text-muted-foreground">
              {batch.valid_rows} jobs
              {batch.status === "analyzing" && " — analyzing..."}
              {batch.status === "pending" && " — not yet analyzed"}
              {batch.status === "done" && " — analyzed"}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}
