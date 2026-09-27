"use client";

import { useEffect, useState } from "react";

import { KeywordMatchCard } from "@/components/job-descriptions/KeywordMatchCard";
import type { MatchResult } from "@/lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  skills: "Skills",
  experience: "Experience",
  education: "Education",
  technology: "Technology",
  keywords: "Keywords",
  responsibilities: "Responsibilities",
  ats_compatibility: "ATS Compatibility",
  location: "Location",
  salary: "Salary",
};

const STATUS_LABELS = { strong: "Strongly matched", weak: "Weakly evidenced", missing: "Missing" } as const;

/**
 * Fetches the match score on mount (GET /api/jobs/{id}/match lazily
 * analyzes + caches on the backend, so there's no separate "analyze" step
 * the way job-descriptions' MatchPanel needs). Not blocking — renders
 * inline below the rest of the page's already-visible content.
 */
export function JobMatchPanel({ jobId }: { jobId: string }) {
  const [result, setResult] = useState<MatchResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function run() {
      try {
        const res = await fetch(`/api/jobs/${jobId}/match`);
        const body = await res.json().catch(() => null);
        if (cancelled) return;
        if (!res.ok) {
          setError(body?.error?.message ?? "Couldn't compute a match score");
          return;
        }
        setResult(body.data as MatchResult);
      } catch {
        if (!cancelled) setError("Couldn't reach the server — check your connection and try again");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    run();
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  if (loading) return <p className="mt-8 text-sm text-muted-foreground">Calculating match score...</p>;
  if (error) return <p className="mt-8 text-sm text-destructive">{error}</p>;
  if (!result) return null;

  const grouped = {
    strong: result.requirements.filter((r) => r.status === "strong"),
    weak: result.requirements.filter((r) => r.status === "weak"),
    missing: result.requirements.filter((r) => r.status === "missing"),
  };

  return (
    <div className="mt-8 flex flex-col gap-6 rounded-xl border border-border/60 p-6">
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
            <span className="text-sm font-medium">{STATUS_LABELS[status]}</span>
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
  );
}
