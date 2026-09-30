"use client";

import { ArrowLeft, Download, RotateCcw, Save } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import { ChipListEditor } from "@/components/resume-versions/ChipListEditor";
import { EducationSection } from "@/components/resume-versions/EducationSection";
import { ExperienceSection } from "@/components/resume-versions/ExperienceSection";
import { OmittedItemsPanel } from "@/components/resume-versions/OmittedItemsPanel";
import { PdfPreviewPane } from "@/components/resume-versions/PdfPreviewPane";
import { ProjectsSection } from "@/components/resume-versions/ProjectsSection";
import { ChipSection, focusOnShrink, ReviewSection, useHeadingFocus } from "@/components/resume-versions/ReviewSection";
import { ScoreTiles } from "@/components/resume-versions/ScoreTiles";
import { WarningsList } from "@/components/resume-versions/WarningsList";
import { SKILL_CATEGORIES } from "@/components/resume/ResumeEditor";
import { Button } from "@/components/ui/button";
import type { EditWarning, OmittedItem, ResumeProfile, ResumeVersionDetail } from "@/lib/types";
import { cn } from "@/lib/utils";
import { cleanProfile } from "@/lib/versionDraft";
import { addBack, fieldDomId, splitProject, swapProject } from "@/lib/versionProfile";

type Status = "idle" | "saving" | "resetting" | "error";

const humanize = (key: string) => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");

export function VersionReview({ initial }: { initial: ResumeVersionDetail }) {
  const [version, setVersion] = useState(initial);
  // The editable draft keeps empty bullets while typing; cleanProfile() is what gets compared and saved.
  const [profile, setProfile] = useState<ResumeProfile>(() => cleanProfile(initial.structured_profile));
  const [warnings, setWarnings] = useState<EditWarning[]>(initial.warnings ?? []);
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState<string | null>(null);
  const [downloadHint, setDownloadHint] = useState(false);
  const [tab, setTab] = useState<"edit" | "preview">("edit");
  // `omitted` only changes on save, so hide items already added back / swapped in until then.
  const [restoredIds, setRestoredIds] = useState<string[]>([]);
  const cancelResetRef = useRef<HTMLButtonElement>(null);
  const stayRef = useRef<HTMLButtonElement>(null);
  const [skillsRef, focusSkills] = useHeadingFocus();
  const [omittedRef, focusOmitted] = useHeadingFocus();
  const [summaryRef] = useHeadingFocus();

  const cleaned = useMemo(() => cleanProfile(profile), [profile]);
  const dirty = useMemo(
    () => JSON.stringify(cleaned) !== JSON.stringify(cleanProfile(version.structured_profile)),
    [cleaned, version],
  );
  const omitted: OmittedItem[] = (version.tailoring_report?.selection?.omitted ?? []).filter((item) => !restoredIds.includes(item.id));
  const stamp = version.edited_at ?? version.created_at;
  const busy = status === "saving" || status === "resetting";
  const backHref = `/job-descriptions/${version.job_description_id}`;
  const pdfHref = `/api/resume-versions/${version.id}/pdf`;

  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  // Inline confirms replace the control that opened them, so move focus into them (the safe choice).
  useEffect(() => {
    if (confirmReset) cancelResetRef.current?.focus();
  }, [confirmReset]);
  useEffect(() => {
    if (confirmLeave) stayRef.current?.focus();
  }, [confirmLeave]);

  function edit(next: (p: ResumeProfile) => ResumeProfile) {
    setProfile(next);
    setNotice(null);
  }

  function accept(next: ResumeVersionDetail, message: string) {
    setVersion(next);
    setProfile(cleanProfile(next.structured_profile));
    setWarnings(next.warnings ?? []);
    setRestoredIds([]);
    setStatus("idle");
    setDownloadHint(false);
    setConfirmLeave(null);
    setNotice(message);
  }

  async function save() {
    setStatus("saving");
    setError(null);
    try {
      const res = await fetch(`/api/resume-versions/${version.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ structured_profile: cleaned }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data) {
        setError(body?.error?.message ?? "Couldn't save — your edits are still here, try again");
        setStatus("error");
        return;
      }
      accept(body.data, "Changes saved — preview and scores updated");
    } catch {
      setError("Couldn't reach the server — your edits are still here, try again");
      setStatus("error");
    }
  }

  async function reset() {
    setStatus("resetting");
    setError(null);
    setConfirmReset(false);
    try {
      const res = await fetch(`/api/resume-versions/${version.id}/reset`, { method: "POST" });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data) {
        setError(body?.error?.message ?? "Couldn't reset — try again");
        setStatus("error");
        return;
      }
      accept(body.data, "Back to the generated version");
    } catch {
      setError("Couldn't reach the server — try again");
      setStatus("error");
    }
  }

  const extraSkillKeys = Object.keys(profile.skills).filter(
    (key) => !SKILL_CATEGORIES.some((c) => c.key === key) && (profile.skills[key]?.length ?? 0) > 0,
  );
  const skillGroups = [...SKILL_CATEGORIES, ...extraSkillKeys.map((key) => ({ key, label: humanize(key) }))];

  return (
    <main className="mx-auto w-full max-w-7xl px-4 pb-36 pt-2 sm:px-6 lg:pb-12">
      <header className="flex flex-col gap-3 border-b border-border/60 bg-background/95 py-3 lg:sticky lg:top-0 lg:z-10 lg:backdrop-blur">
        {confirmLeave ? (
          <div role="group" aria-label="Leave this page?" className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/5 px-3 py-2 text-sm">
            <span className="text-amber-800 dark:text-amber-200">You have unsaved changes —</span>
            <Button variant="outline" size="sm" asChild>
              <Link href={confirmLeave}>Leave without saving</Link>
            </Button>
            <Button ref={stayRef} variant="ghost" size="sm" onClick={() => setConfirmLeave(null)}>Stay</Button>
          </div>
        ) : (
          <Link
            href={backHref}
            onClick={(e) => {
              if (!dirty) return;
              e.preventDefault();
              setConfirmLeave(backHref);
            }}
            className="inline-flex w-fit items-center gap-1 rounded-sm text-sm text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to job
          </Link>
        )}

        <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
          <div className="flex min-w-0 flex-col gap-2">
            <h1 className="break-words text-xl font-semibold text-balance">{`${version.job_title} — v${version.version_number}`}</h1>
            <ScoreTiles match={version.match_result.overall_score} ats={version.ats_result.score} pageCount={version.page_count} />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {version.is_edited && !confirmReset && (
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => setConfirmReset(true)}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" /> {status === "resetting" ? "Resetting…" : "Reset to generated"}
              </Button>
            )}
            {confirmReset && (
              <div role="group" aria-label="Confirm reset" className="flex flex-wrap items-center gap-2 text-sm">
                <span>Undo all your edits?</span>
                <Button variant="destructive" size="sm" disabled={busy} onClick={reset}>Yes, reset</Button>
                <Button ref={cancelResetRef} variant="ghost" size="sm" onClick={() => setConfirmReset(false)}>Cancel</Button>
              </div>
            )}

            {/* One set of Save/Download buttons: a fixed bottom bar below lg, inline in the header from lg. */}
            <div className="fixed inset-x-0 bottom-0 z-20 flex flex-col gap-1 border-t border-border/60 bg-background px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] lg:static lg:items-end lg:border-0 lg:bg-transparent lg:p-0">
              <div className="flex items-center gap-2 [&>*]:flex-1 lg:[&>*]:flex-none">
                <span className="relative inline-flex">
                  <Button className="w-full" disabled={!dirty || busy} onClick={save}>
                    <Save className="h-4 w-4" aria-hidden="true" /> {status === "saving" ? "Saving…" : "Save changes"}
                  </Button>
                  {dirty && (
                    <span role="img" aria-label="Unsaved changes"
                      className="absolute -right-1 -top-1 size-2.5 rounded-full bg-amber-500 ring-2 ring-background" />
                  )}
                </span>
                {dirty ? (
                  <Button variant="outline" onClick={() => setDownloadHint(true)}>
                    <Download className="h-4 w-4" aria-hidden="true" /> Download PDF
                  </Button>
                ) : (
                  <Button variant="outline" asChild>
                    <a href={pdfHref} download>
                      <Download className="h-4 w-4" aria-hidden="true" /> Download PDF
                    </a>
                  </Button>
                )}
              </div>
              {/* Lives beside Save (always on screen: fixed bar below lg, sticky header from lg), not in the editor pane, which is hidden on the Preview tab. */}
              {error && <p role="alert" className="max-w-sm text-sm text-destructive lg:text-right">{error}</p>}
              <p aria-live="polite" className="text-xs text-muted-foreground">
                {dirty && downloadHint ? "Save first so the download includes your edits" : !dirty && notice ? notice : ""}
              </p>
            </div>
          </div>
        </div>
      </header>

      <div role="group" aria-label="View" className="mt-4 grid grid-cols-2 gap-1 rounded-lg border border-border/60 p-1 lg:hidden">
        {(["edit", "preview"] as const).map((t) => (
          <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}
            className="rounded-md py-2 text-sm font-medium text-muted-foreground hover:text-foreground aria-pressed:bg-muted aria-pressed:text-foreground focus-visible:outline-2 focus-visible:outline-primary">
            {t === "edit" ? "Edit" : "Preview"}
          </button>
        ))}
      </div>

      <div className="mt-6 grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        {/* disabled while saving/resetting so keystrokes aren't silently replaced by accept() */}
        <fieldset disabled={busy} aria-busy={busy} className={cn("m-0 flex min-w-0 flex-col gap-6 border-0 p-0", tab !== "edit" && "hidden lg:flex")}>
          <WarningsList warnings={warnings} />

          <ReviewSection title="Summary" headingRef={summaryRef}>
            <textarea
              id={fieldDomId("summary")}
              aria-label="Summary"
              className="min-h-28 w-full scroll-mt-40 rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-primary"
              value={profile.summary ?? ""}
              onChange={(e) => edit((p) => ({ ...p, summary: e.target.value || null }))}
            />
          </ReviewSection>

          <ChipSection title="Key skills" idPrefix="key_skills" items={profile.key_skills ?? []}
            description="Job keywords your resume backs up, listed near the top of the PDF."
            onChange={(next) => edit((p) => ({ ...p, key_skills: next }))} />

          <ExperienceSection experience={profile.experience} onChange={(next) => edit((p) => ({ ...p, experience: next }))} />
          <ProjectsSection projects={profile.projects} onChange={(next) => edit((p) => ({ ...p, projects: next }))} />

          <ReviewSection title="Skills" headingRef={skillsRef}>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {skillGroups.map(({ key, label }) => {
                const items = profile.skills[key] ?? [];
                return (
                  <div key={key} className="flex min-w-0 flex-col gap-1.5">
                    <h3 className="text-sm font-medium">{label}</h3>
                    <ChipListEditor items={items} idPrefix={`skills.${key}`} label={label}
                      onChange={focusOnShrink(items, (next) => edit((p) => ({ ...p, skills: { ...p.skills, [key]: next } })), focusSkills)} />
                  </div>
                );
              })}
            </div>
          </ReviewSection>

          <EducationSection education={profile.education} onChange={(next) => edit((p) => ({ ...p, education: next }))} />
          <ChipSection title="Certifications" idPrefix="certifications" items={profile.certifications}
            onChange={(next) => edit((p) => ({ ...p, certifications: next }))} />
          <ChipSection title="Achievements" idPrefix="achievements" items={profile.achievements}
            onChange={(next) => edit((p) => ({ ...p, achievements: next }))} />
          <ChipSection title="Languages" idPrefix="languages" items={profile.languages}
            onChange={(next) => edit((p) => ({ ...p, languages: next }))} />

          <ReviewSection title="Left out of this version" headingRef={omittedRef}
            description="Adding things back may push the resume past 2 pages — check the page count after saving.">
            <OmittedItemsPanel
              items={omitted}
              projectTitles={profile.projects.map((p) => splitProject(p).title)}
              onAddBack={(item) => {
                setRestoredIds((ids) => [...ids, item.id]);
                edit((p) => addBack(p, item));
                focusOmitted();
              }}
              onSwap={(i, item) => {
                setRestoredIds((ids) => [...ids, item.id]);
                edit((p) => swapProject(p, i, item));
                focusOmitted();
              }}
            />
          </ReviewSection>
        </fieldset>

        <div className={cn("flex min-w-0 flex-col gap-2 lg:sticky lg:top-40 lg:self-start", tab !== "preview" && "hidden lg:flex")}>
          <h2 className="sr-only">PDF preview</h2>
          {dirty && (
            <p className="text-xs text-muted-foreground">The preview shows your last saved version. Save to see your edits.</p>
          )}
          <PdfPreviewPane versionId={version.id} stamp={stamp} updating={busy} />
        </div>
      </div>
    </main>
  );
}
