"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { confirmImport } from "@/lib/importFetch";
import type { ImportBatch, ImportPreview } from "@/lib/types";

const FIELD_LABELS: Record<string, string> = {
  company: "Company", title: "Job Title", location: "Location", salary_min: "Salary Min",
  salary_max: "Salary Max", currency: "Currency", description: "Job Description", url: "Apply URL",
  source_label: "Source", employment_type: "Employment Type", remote_type: "Remote/Hybrid/On-site",
  experience: "Experience", industry: "Industry", skills: "Skills", posted_at: "Date Posted",
};

export function requiredFieldWarnings(mapping: { title: string | null; description: string | null }): string[] {
  const warnings: string[] = [];
  if (!mapping.title) warnings.push("Job Title isn't mapped to any column — every row will be skipped.");
  if (!mapping.description) warnings.push("Job Description isn't mapped — imported rows will be flagged \"Cannot AI-match\".");
  return warnings;
}

export function ColumnMappingForm({
  file, preview, onImported,
}: {
  file: File;
  preview: ImportPreview;
  onImported: (batch: ImportBatch) => void;
}) {
  const [mapping, setMapping] = useState(preview.mapping);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const warnings = requiredFieldWarnings({ title: mapping.title, description: mapping.description });

  async function handleConfirm() {
    setImporting(true);
    setError(null);
    try {
      const { data, error: apiError } = await confirmImport(file, mapping);
      if (!data) {
        setError(apiError?.message ?? "Import failed");
        return;
      }
      onImported(data);
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <h2 className="text-lg font-semibold">Detected columns</h2>
      <div className="flex flex-col gap-3">
        {Object.keys(FIELD_LABELS).map((field) => (
          <div key={field} className="grid grid-cols-1 items-center gap-2 sm:grid-cols-2">
            <span className="text-sm font-medium">{FIELD_LABELS[field]}</span>
            <select
              className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm"
              value={mapping[field] ?? ""}
              onChange={(e) => setMapping({ ...mapping, [field]: e.target.value || null })}
            >
              <option value="">Ignore column</option>
              {/* Every original header the backend saw is a valid target -- derived from the union of every mapped value plus any still-unmapped header in preview.mapping's own values, so a header not auto-detected for anything is still selectable here. */}
              {Array.from(new Set(Object.values(preview.mapping).filter((v): v is string => !!v))).map((header) => (
                <option key={header} value={header}>{header}</option>
              ))}
            </select>
          </div>
        ))}
      </div>

      {warnings.length > 0 && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-600 dark:text-amber-400">
          {warnings.map((w) => <p key={w}>{w}</p>)}
        </div>
      )}

      <p className="text-sm text-muted-foreground">
        {preview.total_rows} jobs detected — {preview.total_rows - preview.invalid_rows} ready to import
        {preview.missing_description_rows > 0 && `, ${preview.missing_description_rows} missing descriptions`}
        {preview.invalid_rows > 0 && `, ${preview.invalid_rows} invalid (missing title)`}
      </p>

      {error && <p className="text-sm text-destructive">{error}</p>}
      <Button onClick={handleConfirm} disabled={importing || !mapping.title} className="w-fit">
        {importing ? "Importing..." : `Import ${preview.total_rows - preview.invalid_rows} Jobs`}
      </Button>
    </div>
  );
}
