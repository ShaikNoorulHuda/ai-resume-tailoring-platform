import type { BulkOperation, ImportBatch, ImportPreview } from "@/lib/types";
import type { ApiEnvelope } from "@/lib/types";

async function _json<T>(res: Response): Promise<ApiEnvelope<T>> {
  return res.json();
}

export async function previewImport(file: File): Promise<ApiEnvelope<ImportPreview>> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch("/api/jobs/import", { method: "POST", body: formData });
  return _json(res);
}

export async function confirmImport(file: File, mapping: Record<string, string | null>): Promise<ApiEnvelope<ImportBatch>> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("mapping", JSON.stringify(mapping));
  const res = await fetch("/api/jobs/import/confirm", { method: "POST", body: formData });
  return _json(res);
}

export async function listImportBatches(): Promise<ApiEnvelope<ImportBatch[]>> {
  const res = await fetch("/api/jobs/imports");
  return _json(res);
}

export async function startAnalyzeBatch(batchId: string): Promise<ApiEnvelope<BulkOperation>> {
  const res = await fetch(`/api/jobs/imports/${batchId}/analyze`, { method: "POST" });
  return _json(res);
}

export async function pollBulkOperation(opId: string): Promise<ApiEnvelope<BulkOperation>> {
  const res = await fetch(`/api/bulk-operations/${opId}`);
  return _json(res);
}
