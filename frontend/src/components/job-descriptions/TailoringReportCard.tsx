"use client";

import { useState } from "react";

import type { TailoringReport } from "@/lib/types";

function Chip({ children, tone }: { children: React.ReactNode; tone: "good" | "muted" }) {
  const cls =
    tone === "good"
      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
      : "border-border/60 bg-muted/40 text-muted-foreground";
  return <span className={`rounded-full border px-2 py-0.5 text-xs ${cls}`}>{children}</span>;
}

export function TailoringReportCard({ report, versionNumber }: { report: TailoringReport; versionNumber: number }) {
  const [showRejections, setShowRejections] = useState(false);
  const rewritten = report.bullets_rewritten;
  const total = report.bullets_total;
  const summaryLabel =
    report.summary === "rewritten"
      ? "rewritten for this job"
      : report.summary === "rewritten_partial"
        ? "rewritten for this job (sentences your resume doesn't support were removed)"
        : report.summary === "omitted"
          ? "not present"
          : "kept from your resume";

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-border/60 bg-muted/20 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-medium">What changed in v{versionNumber}</p>
        <p className="text-xs text-muted-foreground">
          {rewritten} of {total} bullets rewritten · summary {summaryLabel}
        </p>
      </div>

      {report.llm_error && (
        <p className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
          The AI model was unavailable, so this version keeps your original wording and only reorders projects and
          skills for the job. Regenerate once the model is back.
        </p>
      )}

      {report.evidenced_terms.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs font-medium uppercase text-muted-foreground">Job terms your resume evidences</p>
          <div className="flex flex-wrap gap-1.5">
            {report.evidenced_terms.map((term) => (
              <Chip key={term} tone="good">
                {term}
              </Chip>
            ))}
          </div>
        </div>
      )}

      {report.unevidenced_terms.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs font-medium uppercase text-muted-foreground">Job terms not claimed (no evidence in your resume)</p>
          <div className="flex flex-wrap gap-1.5">
            {report.unevidenced_terms.map((term) => (
              <Chip key={term} tone="muted">
                {term}
              </Chip>
            ))}
          </div>
        </div>
      )}

      {report.rejections.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <button
            type="button"
            className="self-start text-xs font-medium text-muted-foreground underline-offset-2 hover:underline"
            onClick={() => setShowRejections((v) => !v)}
          >
            {showRejections ? "Hide" : "Show"} {report.rejections.length} rewrite{report.rejections.length === 1 ? "" : "s"} the
            fact-checker rejected
          </button>
          {showRejections && (
            <ul className="flex flex-col gap-2">
              {report.rejections.map((rejection, index) => (
                <li key={`${rejection.where}-${index}`} className="rounded-md border border-border/60 px-3 py-2 text-xs">
                  <p className="font-mono text-muted-foreground">{rejection.where}</p>
                  {rejection.text && <p className="mt-1 italic">“{rejection.text}”</p>}
                  <ul className="mt-1 list-disc pl-4 text-muted-foreground">
                    {rejection.reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {(report.skills_dropped_as_invented.length > 0 || report.skills_restored.length > 0) && (
        <p className="text-xs text-muted-foreground">
          {report.skills_dropped_as_invented.length > 0 && (
            <>Removed skills the model invented: {report.skills_dropped_as_invented.join(", ")}. </>
          )}
          {report.skills_restored.length > 0 && <>Restored skills the model dropped: {report.skills_restored.join(", ")}.</>}
        </p>
      )}
    </div>
  );
}
