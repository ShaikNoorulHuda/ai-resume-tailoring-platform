"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { KeywordMatchCard } from "@/components/job-descriptions/KeywordMatchCard";
import { TailoringReportCard } from "@/components/job-descriptions/TailoringReportCard";
import type { ResumeVersionDetail, ResumeVersionSummary } from "@/lib/types";

export function TailoredVersionsPanel({
  jobDescriptionId,
  initialVersions,
  hasResume,
}: {
  jobDescriptionId: string;
  initialVersions: ResumeVersionSummary[];
  hasResume: boolean;
}) {
  const [versions, setVersions] = useState<ResumeVersionSummary[]>(initialVersions);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [latest, setLatest] = useState<ResumeVersionDetail | null>(null);

  async function tailor() {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/job-descriptions/${jobDescriptionId}/tailor`, { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't tailor this resume");
        return;
      }
      const body = await res.json();
      const created = body.data as ResumeVersionDetail;
      setVersions((prev) => [created, ...prev]);
      setLatest(created);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setLoading(false);
    }
  }

  async function deleteVersion(id: string) {
    setDeletingId(id);
    try {
      const res = await fetch(`/api/resume-versions/${id}`, { method: "DELETE" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't delete this resume version");
        return;
      }
      setVersions((prev) => prev.filter((v) => v.id !== id));
      setSelected((prev) => prev.filter((s) => s !== id));
      setLatest((prev) => (prev?.id === id ? null : prev));
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setDeletingId(null);
    }
  }

  function toggleSelected(id: string) {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((s) => s !== id);
      if (prev.length >= 2) return [prev[1], id];
      return [...prev, id];
    });
  }

  return (
    <div className="mt-8 flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-lg font-semibold">Tailored Resumes</h2>
        <div className="flex items-center gap-2">
          {selected.length === 2 && (
            <Button variant="ghost" size="sm" asChild>
              <a href={`/resume-versions/compare?a=${selected[0]}&b=${selected[1]}`}>Compare Selected</a>
            </Button>
          )}
          <Button size="sm" onClick={tailor} disabled={loading || !hasResume}>
            {loading ? "Tailoring..." : versions.length > 0 ? "Regenerate" : "Tailor Resume"}
          </Button>
        </div>
      </div>

      {!hasResume && <p className="text-sm text-muted-foreground">Upload a resume first to tailor it for this job.</p>}
      {error && <p className="text-sm text-destructive">{error}</p>}

      {latest && (
        <Button size="sm" asChild className="w-fit">
          <a href={`/resume-versions/${latest.id}`}>Review &amp; edit v{latest.version_number} before downloading</a>
        </Button>
      )}

      {latest?.match_result?.keyword_match && <KeywordMatchCard match={latest.match_result.keyword_match} />}

      {/* An edited version tailored before reports existed gets a selection-only view (no stats to show). */}
      {latest?.tailoring_report && "bullets_total" in latest.tailoring_report && (
        <TailoringReportCard report={latest.tailoring_report} versionNumber={latest.version_number} />
      )}

      {versions.length > 0 && (
        <ul className="flex flex-col gap-2">
          {versions.map((version) => (
            <li
              key={version.id}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-lg border border-border/60 px-4 py-2.5"
            >
              <label className="flex items-center gap-2.5 text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(version.id)}
                  onChange={() => toggleSelected(version.id)}
                  aria-label={`Select v${version.version_number} for comparison`}
                />
                <span className="font-medium">v{version.version_number}</span>
                <span className="text-muted-foreground">{version.overall_score}% match</span>
                <span className="text-muted-foreground">ATS {version.ats_score}/100</span>
              </label>
              <div className="flex items-center gap-2">
                <Button variant="ghost" size="sm" asChild>
                  <a href={`/resume-versions/${version.id}`}>Review &amp; edit</a>
                </Button>
                <Button variant="ghost" size="sm" asChild>
                  <a href={`/api/resume-versions/${version.id}/pdf`}>Download PDF</a>
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteVersion(version.id)}
                  disabled={deletingId === version.id}
                >
                  {deletingId === version.id ? "Deleting..." : "Delete"}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
