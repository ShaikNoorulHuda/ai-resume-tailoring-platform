import type { OmittedItem, ResumeProfile } from "@/lib/types";

// Mirrors backend/app/core/resume_text.py: descriptions and projects are
// newline-separated; a project's first line is its title.
const LEADING_BULLET = /^[•◦▪‣●○■\-*–—]+\s*/;

export function splitBullets(description: string | null | undefined): string[] {
  if (!description) return [];
  return description
    .split("\n")
    .map((line) => line.trim().replace(LEADING_BULLET, "").trim())
    .filter(Boolean);
}

export function joinBullets(bullets: string[]): string | null {
  const cleaned = bullets.map((b) => b.trim()).filter(Boolean);
  return cleaned.length ? cleaned.join("\n") : null;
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

export function addBack(profile: ResumeProfile, item: OmittedItem): ResumeProfile {
  switch (item.kind) {
    case "project":
      return { ...profile, projects: [...profile.projects, item.content] };
    case "experience":
      return item.entry ? { ...profile, experience: [...profile.experience, item.entry] } : profile;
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

export function swapProject(profile: ResumeProfile, keptIndex: number, item: OmittedItem): ResumeProfile {
  return { ...profile, projects: profile.projects.map((p, i) => (i === keptIndex ? item.content : p)) };
}

export function fieldDomId(where: string): string {
  return "field-" + where.replace(/[^a-zA-Z0-9]+/g, "-");
}
