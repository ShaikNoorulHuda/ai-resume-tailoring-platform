"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { KeywordMatch, ResumeProfile } from "@/lib/types";

type Entry = { id: string; label: string };

function entriesOf(profile: ResumeProfile): Entry[] {
  const jobs = profile.experience.map((e, i) => ({
    id: `e${i}`,
    label: [e.title, e.company].filter(Boolean).join(" – ") || `Job ${i + 1}`,
  }));
  const projects = profile.projects.map((p, i) => ({
    id: `p${i}`,
    label: (p.split("\n")[0] || `Project ${i + 1}`).split("|")[0].trim(),
  }));
  return [...jobs, ...projects];
}

/**
 * Job keywords found in / missing from the CV. A missing keyword can be
 * confirmed by the user ("I used this in ...") -- it is then saved to the
 * resume's skill evidence for that job or project, and the next match or
 * tailoring run counts and uses it. Nothing is ever added without that
 * confirmation.
 */
export function KeywordMatchCard({ match, onEvidenceAdded }: { match: KeywordMatch; onEvidenceAdded?: () => void }) {
  const [profile, setProfile] = useState<ResumeProfile | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [entryId, setEntryId] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [added, setAdded] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function startConfirm(keyword: string) {
    setError(null);
    setOpen(keyword);
    if (!profile) {
      const res = await fetch("/api/resume");
      const body = await res.json().catch(() => null);
      const loaded = body?.data?.structured_profile as ResumeProfile | undefined;
      if (!loaded) {
        setError("Couldn't load your resume");
        return;
      }
      setProfile(loaded);
      setEntryId(entriesOf(loaded)[0]?.id ?? "");
    }
  }

  async function confirm(keyword: string) {
    if (!profile || !entryId) return;
    setSaving(true);
    setError(null);
    const current = profile.skill_evidence?.[entryId] ?? { skills: [], notes: [] };
    const next: ResumeProfile = {
      ...profile,
      skill_evidence: {
        ...(profile.skill_evidence ?? {}),
        [entryId]: {
          ...current,
          skills: current.skills.some((s) => s.toLowerCase() === keyword.toLowerCase())
            ? current.skills
            : [...current.skills, keyword],
        },
      },
    };
    try {
      const res = await fetch("/api/resume", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ structured_profile: next }),
      });
      if (!res.ok) {
        setError("Couldn't save — try again");
        return;
      }
      setProfile(next);
      setAdded((prev) => [...prev, keyword]);
      setOpen(null);
      onEvidenceAdded?.();
    } finally {
      setSaving(false);
    }
  }

  const missing = match.missing.filter((k) => !added.includes(k));

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-border/60 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-medium">Job keyword match</p>
        <p className="text-sm">
          <span className="text-2xl font-semibold">{match.score}%</span>{" "}
          <span className="text-muted-foreground">
            {match.matched.length} of {match.total} keywords from this job are in your CV
          </span>
        </p>
      </div>

      {match.matched.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Keywords in your CV">
          {match.matched.map((k) => (
            <li key={k} className="rounded-full bg-emerald-500/10 px-2.5 py-1 text-xs text-emerald-700 dark:text-emerald-300">
              {k}
            </li>
          ))}
          {added.map((k) => (
            <li key={`added-${k}`} className="rounded-full bg-sky-500/10 px-2.5 py-1 text-xs text-sky-700 dark:text-sky-300">
              {k} (confirmed — re-run to count it)
            </li>
          ))}
        </ul>
      )}

      {missing.length > 0 && (
        <div className="flex flex-col gap-2">
          <p className="text-xs text-muted-foreground">
            Not in your CV. If you genuinely have one of these, confirm where you used it and tailoring will include it.
            Leave the rest alone — interviewers ask about every keyword on a CV.
          </p>
          <ul className="flex flex-wrap gap-1.5">
            {missing.map((k) => (
              <li key={k}>
                <button
                  type="button"
                  onClick={() => startConfirm(k)}
                  className="rounded-full border border-border/60 px-2.5 py-1 text-xs text-muted-foreground hover:border-primary hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary"
                >
                  {k} · I have this
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {open && profile && (
        <div className="flex flex-wrap items-center gap-2 rounded-md bg-muted/50 p-3 text-sm">
          <span>
            Where did you use <strong>{open}</strong>?
          </span>
          <select
            value={entryId}
            onChange={(e) => setEntryId(e.target.value)}
            className="rounded-md border border-border bg-background px-2 py-1 text-sm"
            aria-label="Job or project where you used this"
          >
            {entriesOf(profile).map((e) => (
              <option key={e.id} value={e.id}>
                {e.label}
              </option>
            ))}
          </select>
          <Button size="sm" onClick={() => confirm(open)} disabled={saving || !entryId}>
            {saving ? "Saving..." : "Confirm"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setOpen(null)}>
            Cancel
          </Button>
        </div>
      )}
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
