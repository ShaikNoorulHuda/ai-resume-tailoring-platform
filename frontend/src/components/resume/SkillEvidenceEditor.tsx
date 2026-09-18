"use client";

import { listFromFormText, listToFormText } from "@/lib/validation/resumeEditor";
import type { ResumeProfile, SkillEvidence } from "@/lib/types";

type EntryRef = { id: string; heading: string };

function entryRefs(profile: ResumeProfile): EntryRef[] {
  const refs: EntryRef[] = profile.experience.map((entry, index) => ({
    id: `e${index}`,
    heading: [entry.title, entry.company].filter(Boolean).join(" – ") || `Role ${index + 1}`,
  }));
  profile.projects.forEach((project, index) => {
    refs.push({ id: `p${index}`, heading: project.split("\n")[0] || `Project ${index + 1}` });
  });
  return refs;
}

function allSkills(profile: ResumeProfile): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  Object.values(profile.skills).forEach((values) => {
    values.forEach((skill) => {
      const key = skill.trim().toLowerCase();
      if (skill.trim() && !seen.has(key)) {
        seen.add(key);
        out.push(skill.trim());
      }
    });
  });
  return out;
}

function evidenceFor(profile: ResumeProfile, id: string): SkillEvidence {
  return profile.skill_evidence?.[id] ?? { skills: [], notes: [] };
}

export function SkillEvidenceEditor({
  profile,
  onChange,
}: {
  profile: ResumeProfile;
  onChange: (updater: (p: ResumeProfile) => ResumeProfile) => void;
}) {
  const refs = entryRefs(profile);
  const skills = allSkills(profile);

  function update(id: string, patch: Partial<SkillEvidence>) {
    onChange((p) => ({
      ...p,
      skill_evidence: { ...(p.skill_evidence ?? {}), [id]: { ...evidenceFor(p, id), ...patch } },
    }));
  }

  function toggleSkill(id: string, skill: string) {
    onChange((p) => {
      const current = evidenceFor(p, id);
      const has = current.skills.includes(skill);
      const next = has ? current.skills.filter((s) => s !== skill) : [...current.skills, skill];
      return { ...p, skill_evidence: { ...(p.skill_evidence ?? {}), [id]: { ...current, skills: next } } };
    });
  }

  if (refs.length === 0) {
    return <p className="text-sm text-muted-foreground">Add a role or project first.</p>;
  }

  return (
    <div className="flex flex-col gap-4">
      {refs.map((ref) => {
        const evidence = evidenceFor(profile, ref.id);
        return (
          <div key={ref.id} className="flex flex-col gap-3 rounded-lg border border-border/60 p-4">
            <p className="text-sm font-medium">{ref.heading}</p>
            {skills.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {skills.map((skill) => {
                  const active = evidence.skills.includes(skill);
                  return (
                    <button
                      key={skill}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleSkill(ref.id, skill)}
                      className={
                        active
                          ? "rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
                          : "rounded-full border border-border/60 px-2.5 py-0.5 text-xs text-muted-foreground hover:border-foreground/40"
                      }
                    >
                      {skill}
                    </button>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">Add skills above to tick them here.</p>
            )}
            <textarea
              className="min-h-16 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              placeholder={"Extra facts about this " + (ref.id.startsWith("e") ? "role" : "project") + " you never wrote down, one per line — e.g. \"Tracked NLP experiments in MLflow\""}
              value={listToFormText(evidence.notes)}
              onChange={(event) => update(ref.id, { notes: listFromFormText(event.target.value) })}
            />
          </div>
        );
      })}
    </div>
  );
}
