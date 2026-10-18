"use client";

import { CheckCircle2, Circle, HelpCircle, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { SkillEvidenceEditor } from "@/components/resume/SkillEvidenceEditor";
import { BulletListEditor } from "@/components/resume-versions/BulletListEditor";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatDate } from "@/lib/formatDate";
import { cleanProfile, draftBullets, draftProject, writeDraftBullets, writeDraftProject } from "@/lib/versionDraft";
import {
  listFromFormText,
  listToFormText,
  skillsFromFormText,
  skillsToFormText,
} from "@/lib/validation/resumeEditor";
import type { EducationEntry, ExperienceEntry, FieldProvenance, Resume, ResumeProfile } from "@/lib/types";

export const SKILL_CATEGORIES: { key: string; label: string }[] = [
  { key: "programming", label: "Programming" },
  { key: "data", label: "Data" },
  { key: "cloud", label: "Cloud" },
  { key: "ai_ml", label: "AI / ML" },
  { key: "databases", label: "Databases" },
  { key: "tools", label: "Tools" },
];

function ProvenanceBadge({ status }: { status: "explicit" | "inferred" | "missing" | undefined }) {
  if (!status) return null;
  if (status === "explicit") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-emerald-600">
        <CheckCircle2 className="h-3.5 w-3.5" /> Found
      </span>
    );
  }
  if (status === "inferred") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-amber-600">
        <Circle className="h-3.5 w-3.5 fill-current" /> Inferred — please check
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <HelpCircle className="h-3.5 w-3.5" /> Not found — add below
    </span>
  );
}

function emptyExperience(): ExperienceEntry {
  return { title: "", company: null, start_date: null, end_date: null, description: null };
}

function emptyEducation(): EducationEntry {
  return { degree: "", institution: null, start_date: null, end_date: null };
}

type SimpleListField = "certifications" | "languages" | "achievements";

/** skill_evidence is keyed by position ("e1" = experience[1], "p0" =
 * projects[0]), so dropping entries must move the evidence with them —
 * otherwise a removed job's attested skills land on the next job. `kept`
 * lists the surviving old indexes, in their new order. */
function rekeyEvidence(
  evidence: ResumeProfile["skill_evidence"],
  prefix: "e" | "p",
  kept: number[],
): ResumeProfile["skill_evidence"] {
  if (!evidence) return evidence;
  const next = Object.fromEntries(Object.entries(evidence).filter(([id]) => !id.startsWith(prefix)));
  kept.forEach((oldIndex, newIndex) => {
    const entry = evidence[`${prefix}${oldIndex}`];
    if (entry) next[`${prefix}${newIndex}`] = entry;
  });
  return next;
}

/** The profile with experience[index] or projects[index] removed, its
 * skill evidence dropped and later entries' evidence moved down. */
export function withoutEntry(profile: ResumeProfile, field: "experience" | "projects", index: number): ResumeProfile {
  const kept = profile[field].map((_, i) => i).filter((i) => i !== index);
  return {
    ...profile,
    [field]: profile[field].filter((_, i) => i !== index),
    skill_evidence: rekeyEvidence(profile.skill_evidence, field === "experience" ? "e" : "p", kept),
  };
}

/** The canonical profile to save: marked bullets, no blank bullets, and no
 * project added but never filled in. */
export function savableProfile(profile: ResumeProfile): ResumeProfile {
  const cleaned = cleanProfile(profile);
  const kept = cleaned.projects.map((p, i) => (p.trim() ? i : -1)).filter((i) => i >= 0);
  return {
    ...cleaned,
    projects: kept.map((i) => cleaned.projects[i]),
    skill_evidence: rekeyEvidence(cleaned.skill_evidence, "p", kept),
  };
}

export function ResumeEditor({ resume }: { resume: Resume }) {
  const router = useRouter();
  // Descriptions and projects are edited in the draft form (one marked line
  // per bullet, blanks kept while typing); cleanProfile() is what gets saved.
  const [profile, setProfile] = useState<ResumeProfile>(() => cleanProfile(resume.structured_profile));
  const [provenance] = useState<FieldProvenance>(resume.field_provenance);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  async function handleSave() {
    setStatus("saving");
    const res = await fetch("/api/resume", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ structured_profile: savableProfile(profile) }),
    });
    setStatus(res.ok ? "saved" : "error");
    if (res.ok) router.refresh();
  }

  async function handleDelete() {
    setDeleting(true);
    try {
      await fetch("/api/resume", { method: "DELETE" });
      router.refresh();
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border/60 p-4">
        <div>
          <p className="text-sm font-medium">{resume.original_filename}</p>
          <p className="text-xs text-muted-foreground">
            Uploaded {formatDate(resume.uploaded_at)}
          </p>
        </div>
        <a href="/api/resume/download" className="text-sm font-medium text-primary underline">
          Download original
        </a>
      </div>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Personal information</h2>
          <ProvenanceBadge status={provenance?.personal_information} />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-name">Name</Label>
            <Input
              id="pi-name"
              value={profile.personal_information.name ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, name: event.target.value || null },
                }))
              }
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-email">Email</Label>
            <Input
              id="pi-email"
              value={profile.personal_information.email ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, email: event.target.value || null },
                }))
              }
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-phone">Phone</Label>
            <Input
              id="pi-phone"
              value={profile.personal_information.phone ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, phone: event.target.value || null },
                }))
              }
            />
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Summary</h2>
          <ProvenanceBadge status={provenance?.summary} />
        </div>
        <textarea
          className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
          value={profile.summary ?? ""}
          onChange={(event) => setProfile((p) => ({ ...p, summary: event.target.value || null }))}
        />
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Experience</h2>
          <ProvenanceBadge status={provenance?.experience} />
        </div>
        {profile.experience.map((entry, index) => (
          <div key={index} className="flex flex-col gap-3 rounded-lg border border-border/60 p-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Input
                placeholder="Title"
                value={entry.title}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], title: event.target.value };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="Company"
                value={entry.company ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], company: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="Start date"
                value={entry.start_date ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], start_date: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="End date"
                value={entry.end_date ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], end_date: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
            </div>
            <BulletListEditor
              bullets={draftBullets(entry.description)}
              idPrefix={`experience[${index}]`}
              label={entry.title.trim() || `Role ${index + 1}`}
              onChange={(bullets) =>
                setProfile((p) => {
                  const experience = [...p.experience];
                  experience[index] = { ...experience[index], description: writeDraftBullets(bullets) };
                  return { ...p, experience };
                })
              }
            />
            <Button
              variant="ghost"
              size="sm"
              className="w-fit text-destructive"
              onClick={() => setProfile((p) => withoutEntry(p, "experience", index))}
            >
              <Trash2 className="h-4 w-4" /> Remove
            </Button>
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          onClick={() => setProfile((p) => ({ ...p, experience: [...p.experience, emptyExperience()] }))}
        >
          <Plus className="h-4 w-4" /> Add role
        </Button>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Education</h2>
          <ProvenanceBadge status={provenance?.education} />
        </div>
        {profile.education.map((entry, index) => (
          <div key={index} className="grid grid-cols-1 gap-3 rounded-lg border border-border/60 p-4 sm:grid-cols-2">
            <Input
              placeholder="Degree"
              value={entry.degree}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], degree: event.target.value };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="Institution"
              value={entry.institution ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], institution: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="Start date"
              value={entry.start_date ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], start_date: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="End date"
              value={entry.end_date ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], end_date: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Button
              variant="ghost"
              size="sm"
              className="w-fit text-destructive sm:col-span-2"
              onClick={() => setProfile((p) => ({ ...p, education: p.education.filter((_, i) => i !== index) }))}
            >
              <Trash2 className="h-4 w-4" /> Remove
            </Button>
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          onClick={() => setProfile((p) => ({ ...p, education: [...p.education, emptyEducation()] }))}
        >
          <Plus className="h-4 w-4" /> Add education
        </Button>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Skills</h2>
          <ProvenanceBadge status={provenance?.skills} />
        </div>
        <p className="text-sm text-muted-foreground">Comma-separated, grouped by category.</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {SKILL_CATEGORIES.map(({ key, label }) => (
            <div key={key} className="flex flex-col gap-1.5">
              <Label htmlFor={`skill-${key}`}>{label}</Label>
              <Input
                id={`skill-${key}`}
                value={skillsToFormText(profile.skills, key)}
                onChange={(event) =>
                  setProfile((p) => ({ ...p, skills: skillsFromFormText(p.skills, key, event.target.value) }))
                }
              />
            </div>
          ))}
        </div>
      </section>

      <section id="skill-evidence" className="flex scroll-mt-6 flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Skill evidence</h2>
        </div>
        <p className="text-sm text-muted-foreground">
          Tick the skills you genuinely used in each role and project, and add facts you never wrote down. Tailored
          resumes may only name a technology in a role where you confirmed it here or where the role already mentions
          it — this is what lets a tailored version show job-description skills as evidence without inventing anything.
        </p>
        <SkillEvidenceEditor profile={profile} onChange={(updater) => setProfile(updater)} />
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Projects</h2>
          <ProvenanceBadge status={provenance?.projects} />
        </div>
        {profile.projects.map((project, index) => {
          const { title, bullets } = draftProject(project);
          const setProject = (nextTitle: string, nextBullets: string[]) =>
            setProfile((p) => ({
              ...p,
              projects: p.projects.map((q, i) => (i === index ? writeDraftProject(nextTitle, nextBullets) : q)),
            }));
          return (
            <div key={index} className="flex flex-col gap-3 rounded-lg border border-border/60 p-4">
              <Input
                aria-label={`Project ${index + 1} title`}
                placeholder="Project title"
                value={title}
                onChange={(event) => setProject(event.target.value, bullets)}
              />
              <BulletListEditor
                bullets={bullets}
                idPrefix={`projects[${index}]`}
                label={title.trim() || `Project ${index + 1}`}
                onChange={(next) => setProject(title, next)}
              />
              <Button
                variant="ghost"
                size="sm"
                className="w-fit text-destructive"
                onClick={() => setProfile((p) => withoutEntry(p, "projects", index))}
              >
                <Trash2 className="h-4 w-4" /> Remove project
              </Button>
            </div>
          );
        })}
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          onClick={() => setProfile((p) => ({ ...p, projects: [...p.projects, ""] }))}
        >
          <Plus className="h-4 w-4" /> Add project
        </Button>
      </section>

      {(
        [
          ["certifications", "Certifications", profile.certifications],
          ["languages", "Languages", profile.languages],
          ["achievements", "Achievements", profile.achievements],
        ] as [SimpleListField, string, string[]][]
      ).map(([key, label, items]) => (
        <section key={key} className="flex flex-col gap-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-medium">{label}</h2>
            <ProvenanceBadge status={provenance?.[key]} />
          </div>
          <p className="text-sm text-muted-foreground">One per line.</p>
          <textarea
            className="min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={listToFormText(items)}
            onChange={(event) =>
              setProfile((p): ResumeProfile => ({ ...p, [key]: listFromFormText(event.target.value) }))
            }
          />
        </section>
      ))}

      <div className="flex items-center gap-3 border-t border-border/60 pt-6">
        <Button onClick={handleSave} disabled={status === "saving"}>
          {status === "saving" ? "Saving..." : "Save changes"}
        </Button>
        {status === "saved" && <p className="text-sm text-muted-foreground">Saved.</p>}
        {status === "error" && <p className="text-sm text-destructive">Couldn&apos;t save — try again.</p>}
      </div>

      <div className="flex flex-col gap-3 rounded-lg border border-destructive/30 p-6">
        <h2 className="text-lg font-medium text-destructive">Delete resume</h2>
        <p className="text-sm text-muted-foreground">
          Removes your uploaded resume and everything extracted from it.
        </p>
        {!confirmingDelete ? (
          <Button variant="destructive" className="w-fit" onClick={() => setConfirmingDelete(true)}>
            Delete resume
          </Button>
        ) : (
          <div className="flex gap-3">
            <Button variant="destructive" onClick={handleDelete} disabled={deleting}>
              {deleting ? "Deleting..." : "Yes, delete my resume"}
            </Button>
            <Button variant="outline" onClick={() => setConfirmingDelete(false)} disabled={deleting}>
              Cancel
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
