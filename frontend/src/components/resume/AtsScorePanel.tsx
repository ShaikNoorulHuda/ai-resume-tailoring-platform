import type { AtsScoreResult } from "@/lib/types";

export function AtsScorePanel({ result }: { result: AtsScoreResult }) {
  return (
    <div className="mb-8 flex flex-col gap-3 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">ATS Score</h2>
        <span className="text-2xl font-semibold">{result.score}/100</span>
      </div>
      {result.issues.length === 0 ? (
        <p className="text-sm text-emerald-600 dark:text-emerald-400">No issues found</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {result.issues.map((issue) => (
            <li key={issue.check} className="text-sm text-amber-600 dark:text-amber-400">
              {issue.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
