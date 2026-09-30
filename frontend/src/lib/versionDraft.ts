import type { ResumeProfile } from "@/lib/types";
import { BULLET_MARK, joinBullets, joinProject, splitBullets, splitProject } from "@/lib/versionProfile";

// splitBullets/joinBullets drop empty lines, which is right for what gets
// saved but wrong while typing: a just-added "" bullet, or a bullet cleared
// to retype, would vanish on the next render. While editing, descriptions and
// projects keep one "• "-marked line per bullet *including* empty ones (the
// same marked form the backend stores, so drafts start from cleanProfile());
// cleanProfile() turns that draft back into the canonical form before
// comparing or saving.

const oneLine = (s: string) => s.replace(/\r?\n/g, " ");
const unmark = (line: string) => (line.startsWith(BULLET_MARK) ? line.slice(BULLET_MARK.length) : line);
const mark = (bullet: string) => BULLET_MARK + oneLine(bullet);

export function draftBullets(description: string | null): string[] {
  return description == null ? [] : description.split("\n").map(unmark);
}

export function writeDraftBullets(bullets: string[]): string | null {
  return bullets.length ? bullets.map(mark).join("\n") : null;
}

export function draftProject(project: string): { title: string; bullets: string[] } {
  const [title, ...bullets] = project.split("\n");
  return { title, bullets: bullets.map(unmark) };
}

export function writeDraftProject(title: string, bullets: string[]): string {
  return [oneLine(title), ...bullets.map(mark)].join("\n");
}

export function cleanProfile(profile: ResumeProfile): ResumeProfile {
  return {
    ...profile,
    experience: profile.experience.map((e) => ({ ...e, description: joinBullets(splitBullets(e.description)) })),
    projects: profile.projects.map((p) => {
      const { title, bullets } = splitProject(p);
      return joinProject(title, bullets);
    }),
  };
}
