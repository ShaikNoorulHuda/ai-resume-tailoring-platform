import { describe, expect, it } from "vitest";

import type { OmittedItem, ResumeProfile } from "@/lib/types";
import {
  addBack, fieldDomId, joinBullets, joinProject, moveItem, removeItem, splitBullets, splitProject, swapProject,
} from "@/lib/versionProfile";

const profile = (): ResumeProfile => ({
  personal_information: { name: "Jane", email: null, phone: null },
  summary: "S",
  education: [],
  experience: [{ title: "Eng", company: "Acme", start_date: null, end_date: null, description: "One.\nTwo." }],
  projects: ["Chatbot\nBuilt bot.", "CLI\nWrote CLI."],
  skills: { programming: ["Python"], tools: [] },
  certifications: [],
  languages: [],
  achievements: [],
  key_skills: ["Python"],
});

const item = (over: Partial<OmittedItem>): OmittedItem => ({
  id: "x", kind: "project", title: "T", content: "T", score: 0, reason: "low_match", detail: "", ...over,
});

describe("bullets and projects", () => {
  it("round-trips the backend's newline format", () => {
    expect(splitBullets("One.\n\n• Two.")).toEqual(["One.", "Two."]);
    expect(joinBullets(splitBullets("One.\nTwo."))).toBe("One.\nTwo.");
    expect(joinBullets(["", "  "])).toBeNull();
    expect(splitProject("Title\nA.\nB.")).toEqual({ title: "Title", bullets: ["A.", "B."] });
    expect(joinProject("Title", [])).toBe("Title");
    expect(joinProject("Title", ["A."])).toBe("Title\nA.");
  });
});

describe("list ops", () => {
  it("moves and removes without mutating", () => {
    const list = ["a", "b", "c"];
    expect(moveItem(list, 0, 1)).toEqual(["b", "a", "c"]);
    expect(moveItem(list, 0, -1)).toEqual(["a", "b", "c"]);
    expect(removeItem(list, 1)).toEqual(["a", "c"]);
    expect(list).toEqual(["a", "b", "c"]);
  });
});

describe("addBack", () => {
  it("adds a project at the end", () => {
    const next = addBack(profile(), item({ kind: "project", content: "Recipe\nMade site." }));
    expect(next.projects.at(-1)).toBe("Recipe\nMade site.");
  });

  it("adds a bullet to its parent job", () => {
    const next = addBack(profile(), item({ kind: "experience_bullet", content: "Three.", parent: { kind: "experience", title: "Eng – Acme" } }));
    expect(next.experience[0].description).toBe("One.\nTwo.\nThree.");
  });

  it("adds a bullet to its parent project", () => {
    const next = addBack(profile(), item({ kind: "project_bullet", content: "Added API.", parent: { kind: "project", title: "Chatbot" } }));
    expect(next.projects[0]).toBe("Chatbot\nBuilt bot.\nAdded API.");
  });

  it("adds a skill to its category and a whole job", () => {
    const withSkill = addBack(profile(), item({ kind: "skill", content: "Docker", category: "tools" }));
    expect(withSkill.skills.tools).toEqual(["Docker"]);
    const entry = { title: "Barista", company: "Cafe", start_date: null, end_date: null, description: "Coffee." };
    expect(addBack(profile(), item({ kind: "experience", entry })).experience.at(-1)).toEqual(entry);
  });

  it("adds certifications, achievements, key skills", () => {
    const p = addBack(addBack(addBack(profile(),
      item({ kind: "certification", content: "AWS" })), item({ kind: "achievement", content: "Won" })), item({ kind: "key_skill", content: "NLP" }));
    expect(p.certifications).toEqual(["AWS"]);
    expect(p.achievements).toEqual(["Won"]);
    expect(p.key_skills).toEqual(["Python", "NLP"]);
  });

  it("falls back to the first job when the parent is gone", () => {
    const next = addBack(profile(), item({ kind: "experience_bullet", content: "X.", parent: { kind: "experience", title: "Gone" } }));
    expect(next.experience[0].description).toBe("One.\nTwo.\nX.");
  });
});

describe("swapProject", () => {
  it("replaces the chosen project in place", () => {
    const next = swapProject(profile(), 1, item({ kind: "project", content: "Recipe\nMade site." }));
    expect(next.projects).toEqual(["Chatbot\nBuilt bot.", "Recipe\nMade site."]);
  });
});

it("builds stable DOM ids from warning paths", () => {
  expect(fieldDomId("experience[0].bullets[2]")).toBe("field-experience-0-bullets-2-");
});
