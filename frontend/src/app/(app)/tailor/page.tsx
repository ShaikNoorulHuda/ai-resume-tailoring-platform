import Link from "next/link";

import { serverGet } from "@/lib/api";
import { formatDate } from "@/lib/formatDate";
import type { ResumeVersionSummary } from "@/lib/types";

export default async function TailorPage() {
  const { body } = await serverGet<ResumeVersionSummary[]>("/api/resume-versions");
  const versions = body.data ?? [];

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Resume Tailor</h1>

      {versions.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Tailor a resume from any job description&apos;s page to see it here.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {versions.map((version) => (
            <li
              key={version.id}
              className="flex items-center justify-between gap-4 rounded-lg border border-border/60 px-4 py-3"
            >
              <div>
                <Link href={`/job-descriptions/${version.job_description_id}`} className="font-medium hover:underline">
                  {version.job_title}
                </Link>
                <p className="text-xs text-muted-foreground">
                  v{version.version_number} — {formatDate(version.created_at)}
                </p>
              </div>
              <div className="flex items-center gap-4 text-sm text-muted-foreground">
                <span>{version.overall_score}% match</span>
                <span>ATS {version.ats_score}/100</span>
                <a href={`/api/resume-versions/${version.id}/pdf`} className="text-primary hover:underline">
                  Download PDF
                </a>
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
