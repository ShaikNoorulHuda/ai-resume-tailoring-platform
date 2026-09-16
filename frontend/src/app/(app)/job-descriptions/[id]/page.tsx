import { notFound } from "next/navigation";

import { DeleteJobDescriptionButton } from "@/components/job-descriptions/DeleteJobDescriptionButton";
import { MatchPanel } from "@/components/job-descriptions/MatchPanel";
import { TailoredVersionsPanel } from "@/components/job-descriptions/TailoredVersionsPanel";
import { serverGet } from "@/lib/api";
import { formatDate } from "@/lib/formatDate";
import type { JobDescription, Resume, ResumeVersionSummary } from "@/lib/types";

export default async function JobDescriptionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<JobDescription>(`/api/job-descriptions/${id}`);

  if (status === 404 || !body.data) {
    notFound();
  }

  const jd = body.data;
  const { body: resumeBody } = await serverGet<Resume>("/api/resume");
  const { body: versionsBody } = await serverGet<ResumeVersionSummary[]>(`/api/job-descriptions/${id}/versions`);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <div className="mb-6 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{jd.title}</h1>
          <p className="text-sm text-muted-foreground">
            {jd.source === "url" ? `From ${jd.source_url}` : "Pasted"} — saved{" "}
            {formatDate(jd.created_at)}
          </p>
        </div>
        <DeleteJobDescriptionButton id={jd.id} />
      </div>
      <pre className="whitespace-pre-wrap rounded-lg border border-border/60 p-6 text-sm">{jd.raw_text}</pre>
      <MatchPanel jobDescriptionId={jd.id} initiallyAnalyzed={jd.analyzed_at !== null} hasResume={resumeBody.data !== null} />
      <TailoredVersionsPanel
        jobDescriptionId={jd.id}
        initialVersions={versionsBody.data ?? []}
        hasResume={resumeBody.data !== null}
      />
    </main>
  );
}
