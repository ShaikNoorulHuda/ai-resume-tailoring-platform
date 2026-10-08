import type { OmittedItem, ResumeProfile } from "@/lib/types";

// Mirrors backend/app/core/resume_text.py exactly (split_bullets, join_bullets,
// split_project, join_project) — the review page must read a description the
// way the backend renders it. Test cases are shared with
// backend/tests/test_resume_text.py.
const LEADING_BULLET = /^[•◦▪‣●○■\-*–—]+\s*/;
// Python's str.splitlines() boundaries.
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029]/;
const SENTENCE_END = [".", "!", "?", ":", ";"];

// Every description this app writes marks each bullet, so a bullet without
// closing punctuation is never read back as a continuation of the previous one.
export const BULLET_MARK = "• ";

const stripBullet = (line: string) => line.trim().replace(LEADING_BULLET, "").trim();

/** A line starting with a bullet glyph always starts a new bullet; a glyph-less
 * line continues the previous bullet only when that one didn't end a sentence
 * (hard-wrapped PDF text). */
export function splitBullets(description: string | null | undefined): string[] {
  if (!description) return [];
  const bullets: string[] = [];
  for (const raw of description.split(LINE_BREAK)) {
    const line = raw.trim();
    if (!line) continue;
    const startsNew = LEADING_BULLET.test(line);
    const text = stripBullet(line);
    if (!text) continue;
    const last = bullets.at(-1);
    if (last !== undefined && !startsNew && !SENTENCE_END.some((end) => last.endsWith(end))) {
      bullets[bullets.length - 1] = `${last} ${text}`;
    } else {
      bullets.push(text);
    }
  }
  return bullets;
}

const oneLine = (text: string) =>
  text.split(LINE_BREAK).map((part) => part.trim()).filter(Boolean).join(" ");

export function joinBullets(bullets: string[]): string | null {
  const cleaned = bullets.map(oneLine).filter(Boolean);
  return cleaned.length ? cleaned.map((b) => BULLET_MARK + b).join("\n") : null;
}

export function splitProject(project: string): { title: string; bullets: string[] } {
  const newline = project.indexOf("\n");
  const title = (newline === -1 ? project : project.slice(0, newline)).trim().replace(LEADING_BULLET, "").trim();
  return { title, bullets: newline === -1 ? [] : splitBullets(project.slice(newline + 1)) };
}

export function joinProject(title: string, bullets: string[]): string {
  const body = joinBullets(bullets);
  return body ? `${title}\n${body}` : title;
}

export function moveItem<T>(items: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (target < 0 || target >= items.length) return items.slice();
  const next = items.slice();
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function removeItem<T>(items: T[], index: number): T[] {
  return items.filter((_, i) => i !== index);
}

const heading = (title: string, company: string | null) => [title, company].filter(Boolean).join(" – ");

// Brought-back text may predate the marked form (older versions), so re-mark it.
const canonicalProject = (project: string) => {
  const { title, bullets } = splitProject(project);
  return joinProject(title, bullets);
};

export function addBack(profile: ResumeProfile, item: OmittedItem): ResumeProfile {
  switch (item.kind) {
    case "project":
      return { ...profile, projects: [...profile.projects, canonicalProject(item.content)] };
    case "experience":
      return item.entry
        ? { ...profile, experience: [...profile.experience, { ...item.entry, description: joinBullets(splitBullets(item.entry.description)) }] }
        : profile;
    case "experience_bullet": {
      if (!profile.experience.length) return profile;
      const found = profile.experience.findIndex((e) => heading(e.title, e.company) === item.parent?.title);
      const index = found === -1 ? 0 : found;
      const experience = profile.experience.map((e, i) =>
        i === index ? { ...e, description: joinBullets([...splitBullets(e.description), item.content]) } : e
      );
      return { ...profile, experience };
    }
    case "project_bullet": {
      const found = profile.projects.findIndex((p) => splitProject(p).title === item.parent?.title);
      if (found === -1) return { ...profile, projects: [...profile.projects, joinProject(item.parent?.title ?? "Project", [item.content])] };
      const projects = profile.projects.map((p, i) => {
        if (i !== found) return p;
        const { title, bullets } = splitProject(p);
        return joinProject(title, [...bullets, item.content]);
      });
      return { ...profile, projects };
    }
    case "skill": {
      const category = item.category ?? "tools";
      return { ...profile, skills: { ...profile.skills, [category]: [...(profile.skills[category] ?? []), item.content] } };
    }
    case "certification":
      return { ...profile, certifications: [...profile.certifications, item.content] };
    case "achievement":
      return { ...profile, achievements: [...profile.achievements, item.content] };
    case "key_skill":
      return { ...profile, key_skills: [...(profile.key_skills ?? []), item.content] };
  }
}

const norm = (text: string) => text.replace(/\s+/g, " ").trim().toLowerCase();

/** Whether a left-out item is in the draft again (added back, or retyped).
 * Mirrors backend version_edits._present, which decides the same thing on
 * save, so the panel matches what the server will list. */
export function isPresent(item: OmittedItem, profile: ResumeProfile): boolean {
  const content = norm(item.content ?? "");
  const has = (values: string[] | undefined) => (values ?? []).some((v) => norm(v) === content);
  switch (item.kind) {
    case "project":
      return profile.projects.some((p) => norm(splitProject(p).title) === norm(splitProject(item.content).title));
    case "experience_bullet":
    case "project_bullet":
      return has([
        ...profile.experience.flatMap((e) => splitBullets(e.description)),
        ...profile.projects.flatMap((p) => splitProject(p).bullets),
      ]);
    case "skill":
      return has(Object.values(profile.skills).flat());
    case "experience":
      return profile.experience.some((e) => e.title === item.entry?.title && e.company === item.entry?.company);
    case "certification":
      return has(profile.certifications);
    case "achievement":
      return has(profile.achievements);
    case "key_skill":
      return has(profile.key_skills);
  }
}

export function swapProject(profile: ResumeProfile, keptIndex: number, item: OmittedItem): ResumeProfile {
  return { ...profile, projects: profile.projects.map((p, i) => (i === keptIndex ? canonicalProject(item.content) : p)) };
}

export function fieldDomId(where: string): string {
  return "field-" + where.replace(/[^a-zA-Z0-9]+/g, "-");
}
