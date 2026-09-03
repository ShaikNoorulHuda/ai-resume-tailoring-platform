import { notFound } from "next/navigation";

import { serverGet } from "@/lib/api";
import type { VersionComparison } from "@/lib/types";

function ScoreCard({ label, version }: { label: string; version: VersionComparison["a"] }) {
  return (
    <div className="flex flex-1 flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div>
        <p className="text-xs font-medium uppercase text-muted-foreground">{label}</p>
        <p className="text-lg font-semibold">
          {version.job_title} — v{version.version_number}
        </p>
      </div>
      <div>
        <p className="text-3xl font-semibold">{version.overall_score}% Match</p>
        <p className="text-sm text-muted-foreground">ATS Score: {version.ats_result.score}/100</p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(version.match_result.categories).map(([key, value]) => (
          <div key={key} className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{key}</span>
            <span className="text-sm font-medium">{value}%</span>
          </div>
        ))}
      </div>
      {version.ats_result.issues.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase text-muted-foreground">ATS Issues</span>
          <ul className="flex flex-col gap-1">
            {version.ats_result.issues.map((issue) => (
              <li key={issue.check} className="text-sm text-amber-600 dark:text-amber-400">
                {issue.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default async function CompareVersionsPage({
  searchParams,
}: {
  searchParams: Promise<{ a?: string; b?: string }>;
}) {
  const { a, b } = await searchParams;
  if (!a || !b) {
    notFound();
  }

  const { status, body } = await serverGet<VersionComparison>(
    `/api/resume-versions/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`,
  );
  if (status === 404 || !body.data) {
    notFound();
  }

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">Compare Versions</h1>
      <div className="flex flex-col gap-6 sm:flex-row">
        <ScoreCard label="Version A" version={body.data.a} />
        <ScoreCard label="Version B" version={body.data.b} />
      </div>
    </main>
  );
}
