"use client";

import { useState } from "react";

import { KeywordMatchCard } from "@/components/job-descriptions/KeywordMatchCard";
import { Button } from "@/components/ui/button";
import type { MatchResult } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  skills: "Skills",
  experience: "Experience",
  education: "Education",
  technology: "Technology",
  keywords: "Keywords",
  responsibilities: "Responsibilities",
  ats_compatibility: "ATS Compatibility",
};

const STATUS_LABELS = {
  strong: "Strongly matched",
  weak: "Weakly evidenced",
  missing: "Missing",
} as const;

const STATUS_COLORS = {
  strong: "text-emerald-600 dark:text-emerald-400",
  weak: "text-amber-600 dark:text-amber-400",
  missing: "text-destructive",
} as const;

export function MatchPanel({
  jobDescriptionId,
  initiallyAnalyzed,
  hasResume,
}: {
  jobDescriptionId: string;
  initiallyAnalyzed: boolean;
  hasResume: boolean;
}) {
  const [result, setResult] = useState<MatchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analyzed, setAnalyzed] = useState(initiallyAnalyzed);

  async function runMatch(force: boolean) {
    setLoading(true);
    setError(null);
    try {
      if (!analyzed || force) {
        const analyzeRes = await fetch(
          `/api/job-descriptions/${jobDescriptionId}/analyze${force ? "?force=true" : ""}`,
          { method: "POST" }
        );
        if (!analyzeRes.ok) {
          const body = await analyzeRes.json().catch(() => null);
          setError(body?.error?.message ?? "Couldn't analyze this job description");
          return;
        }
        setAnalyzed(true);
      }

      const matchRes = await fetch(`/api/job-descriptions/${jobDescriptionId}/match`);
      if (!matchRes.ok) {
        const body = await matchRes.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't compute a match score");
        return;
      }
      const body = await matchRes.json();
      setResult(body.data as MatchResult);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setLoading(false);
    }
  }

  const grouped = result
    ? {
        strong: result.requirements.filter((r) => r.status === "strong"),
        weak: result.requirements.filter((r) => r.status === "weak"),
        missing: result.requirements.filter((r) => r.status === "missing"),
      }
    : null;

  return (
    <div className="mt-8 flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-lg font-semibold">Resume Match</h2>
        <div className="flex items-center gap-2">
          {result && (
            <Button variant="ghost" size="sm" onClick={() => runMatch(true)} disabled={loading || !hasResume}>
              Re-analyze
            </Button>
          )}
          <Button size="sm" onClick={() => runMatch(false)} disabled={loading || !hasResume}>
            {loading ? "Analyzing..." : analyzed ? "View Match" : "Analyze Match"}
          </Button>
        </div>
      </div>

      {!hasResume && <p className="text-sm text-muted-foreground">Upload a resume first to see how it matches this job.</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}

      {result && grouped && (
        <div className="flex flex-col gap-6">
          <p className="text-3xl font-semibold">{result.overall_score}% Match</p>

          {result.keyword_match && <KeywordMatchCard match={result.keyword_match} />}

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {Object.entries(result.categories).map(([key, value]) => (
              <div key={key} className="flex flex-col gap-1">
                <span className="text-xs text-muted-foreground">{CATEGORY_LABELS[key] ?? key}</span>
                <div className="h-1.5 w-full rounded-full bg-muted">
                  <div className="h-1.5 rounded-full bg-primary" style={{ width: `${value}%` }} />
                </div>
                <span className="text-xs font-medium">{value}%</span>
              </div>
            ))}
          </div>

          {(["missing", "weak", "strong"] as const).map((status) =>
            grouped[status].length > 0 ? (
              <div key={status} className="flex flex-col gap-1.5">
                <span className={`text-sm font-medium ${STATUS_COLORS[status]}`}>{STATUS_LABELS[status]}</span>
                <ul className="flex flex-wrap gap-1.5">
                  {grouped[status].map((req, index) => (
                    <li
                      key={`${req.text}-${index}`}
                      className="rounded-full border border-border/60 px-2.5 py-1 text-xs text-muted-foreground"
                    >
                      {req.text}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null
          )}
        </div>
      )}
    </div>
  );
}
