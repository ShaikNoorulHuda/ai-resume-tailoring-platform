import Link from "next/link";

import { JobDescriptionForm } from "@/components/job-descriptions/JobDescriptionForm";
import { serverGet } from "@/lib/api";
import { formatDate } from "@/lib/formatDate";
import type { JobDescriptionSummary } from "@/lib/types";

export default async function JobDescriptionsPage() {
  const { body } = await serverGet<JobDescriptionSummary[]>("/api/job-descriptions");
  const jobDescriptions = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Job Descriptions</h1>

      <JobDescriptionForm />

      <div className="mt-10 flex flex-col gap-3">
        {jobDescriptions.length === 0 ? (
          <p className="text-sm text-muted-foreground">No job descriptions saved yet.</p>
        ) : (
          jobDescriptions.map((jd) => (
            <Link
              key={jd.id}
              href={`/job-descriptions/${jd.id}`}
              className="flex items-center justify-between rounded-lg border border-border/60 p-4 transition-colors hover:bg-muted"
            >
              <div>
                <p className="text-sm font-medium">{jd.title}</p>
                <p className="text-xs text-muted-foreground">
                  {jd.source === "url" ? "From URL" : "Pasted"} — {formatDate(jd.created_at)}
                </p>
              </div>
            </Link>
          ))
        )}
      </div>
    </main>
  );
}
