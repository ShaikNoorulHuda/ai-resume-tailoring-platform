import { ExternalLink } from "lucide-react";
import { notFound } from "next/navigation";

import { JobMatchPanel } from "@/components/jobs/JobMatchPanel";
import { SaveHideButtons } from "@/components/jobs/SaveHideButtons";
import { TailorResumeButton } from "@/components/jobs/TailorResumeButton";
import { serverGet } from "@/lib/api";
import { formatDate } from "@/lib/formatDate";
import type { JobSummary } from "@/lib/types";

const REMOTE_LABELS: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", on_site: "On-site" };

export default async function JobDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobSummary>(`/api/jobs/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const job = body.data;
  const salary =
    job.salary_min != null || job.salary_max != null
      ? `${job.currency ?? ""} ${job.salary_min?.toLocaleString() ?? "?"} – ${job.currency ?? ""} ${job.salary_max?.toLocaleString() ?? "?"}`
      : null;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{job.title}</h1>
          <p className="text-sm text-muted-foreground">
            {job.company} — {job.location}
            {job.source_count > 1 && ` — Available on ${job.source_count} sources`}
          </p>
          <div className="mt-2 flex flex-wrap gap-3 text-xs text-muted-foreground">
            {job.employment_type && <span className="capitalize">{job.employment_type}</span>}
            {job.remote_type && <span>{REMOTE_LABELS[job.remote_type] ?? job.remote_type}</span>}
            {salary && <span>{salary}</span>}
            {job.posted_at && <span>Posted {formatDate(job.posted_at)}</span>}
          </div>
        </div>
        <SaveHideButtons jobId={job.id} initialState={job.state} />
      </div>

      <JobMatchPanel jobId={job.id} />

      <div className="mt-8 flex flex-col gap-3">
        <h2 className="text-lg font-semibold">Description</h2>
        <p className="whitespace-pre-wrap rounded-lg border border-border/60 p-6 text-sm">{job.description}</p>
      </div>

      <div className="mt-8 flex items-center gap-4">
        <TailorResumeButton job={job} />
        <a
          href={job.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline"
        >
          Open Original <ExternalLink className="size-3.5" />
        </a>
      </div>
    </main>
  );
}
