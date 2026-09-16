import Link from "next/link";

import { ApplicationStatusSelect } from "@/components/jobs/ApplicationStatusSelect";
import { OriginalJdDialog } from "@/components/jobs/OriginalJdDialog";
import { SaveHideButtons } from "@/components/jobs/SaveHideButtons";
import { Card, CardContent } from "@/components/ui/card";
import { formatDate } from "@/lib/formatDate";
import type { JobState, JobSummary } from "@/lib/types";

const REMOTE_LABELS: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", on_site: "On-site" };

function formatSalary(job: JobSummary): string | null {
  if (job.salary_min == null && job.salary_max == null) return null;
  const currency = job.currency ?? "";
  const min = job.salary_min != null ? Math.round(job.salary_min).toLocaleString() : null;
  const max = job.salary_max != null ? Math.round(job.salary_max).toLocaleString() : null;
  // currency is a 3-letter ISO code (GBP/USD/EUR/...), not a symbol --
  // needs a space to read as "GBP 60,000" rather than "GBP60,000".
  if (min && max) return `${currency} ${min} – ${currency} ${max}`;
  return `${currency} ${min ?? max}`;
}

export function JobCard({ job, onStateChange }: { job: JobSummary; onStateChange?: (state: JobState) => void }) {
  const salary = formatSalary(job);

  return (
    <Card>
      <CardContent className="flex flex-col gap-2">
        <div className="flex items-start justify-between gap-4">
          <div>
            <Link href={`/jobs/${job.id}`} className="text-sm font-medium hover:underline">
              {job.title}
            </Link>
            <p className="text-xs text-muted-foreground">
              {job.company} — {job.location}
            </p>
          </div>
          {job.source_count > 1 && (
            <span className="shrink-0 rounded-full border border-border/60 px-2 py-0.5 text-xs text-muted-foreground">
              Available on {job.source_count} sources
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
          {job.remote_type && <span>{REMOTE_LABELS[job.remote_type] ?? job.remote_type}</span>}
          {salary && <span>{salary}</span>}
          {job.experience_level && <span className="capitalize">{job.experience_level}</span>}
          {job.posted_at && <span>{formatDate(job.posted_at)}</span>}
          <span className="capitalize">{job.source}</span>
          {job.source_type !== "native_provider" && (
            <span className="shrink-0 rounded-full border border-border/60 px-2 py-0.5 text-xs text-muted-foreground">
              External Import{job.original_source_label ? ` — ${job.original_source_label}` : ""}
            </span>
          )}
          {job.priority && (
            <span
              className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${
                job.priority === "Apply First"
                  ? "bg-red-500/10 text-red-600 dark:text-red-400"
                  : job.priority === "Strong Match"
                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                    : job.priority === "Consider"
                      ? "bg-amber-500/10 text-amber-600 dark:text-amber-400"
                      : "bg-muted text-muted-foreground"
              }`}
              title="Based on your profile fit — not a prediction of hiring outcome."
            >
              {job.priority}
            </span>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2">
          <SaveHideButtons jobId={job.id} initialState={job.state} onStateChange={onStateChange} />
          <ApplicationStatusSelect jobId={job.id} initialStatus={job.application_status} />
          <OriginalJdDialog importRaw={job.import_raw} />
        </div>
      </CardContent>
    </Card>
  );
}
