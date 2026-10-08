import { describe, expect, it } from "vitest";

import type { OmittedItem, ResumeProfile } from "@/lib/types";
import {
  addBack, fieldDomId, isPresent, joinBullets, joinProject, moveItem, removeItem, splitBullets, splitProject, swapProject,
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

// Mirrors SPLIT_CASES in backend/tests/test_resume_text.py — keep both lists in step.
const SPLIT_CASES: [string, string[]][] = [
  ["", []],
  ["One.\nTwo.", ["One.", "Two."]],
  ["One.\n\n• Two.", ["One.", "Two."]],
  ["• Built Python APIs\n• Deployed Docker services", ["Built Python APIs", "Deployed Docker services"]],
  // Raw PDF text: a glyph-less line after an unfinished line is a wrapped continuation.
  ["• Built Python APIs for the\nbilling team.\n• Wrote SQL reports", ["Built Python APIs for the billing team.", "Wrote SQL reports"]],
  ["Built Python APIs\nDeployed Docker services", ["Built Python APIs Deployed Docker services"]],
  ["Led the team:\nshipped v2", ["Led the team:", "shipped v2"]],
  ["- dash bullet\n* star bullet\n– en dash", ["dash bullet", "star bullet", "en dash"]],
  ["  •   padded  \r\n•\n• \n• next", ["padded", "next"]],
  ["• • doubled glyph", ["• doubled glyph"]],
];

describe("bullets and projects", () => {
  it.each(SPLIT_CASES)("splits %j exactly like the backend", (description, bullets) => {
    expect(splitBullets(description)).toEqual(bullets);
  });

  it("joins with a bullet mark per line so unpunctuated bullets split back apart", () => {
    const bullets = ["Built Python APIs", "Deployed Docker services", "Wrote SQL reports"];
    expect(joinBullets(bullets)).toBe("• Built Python APIs\n• Deployed Docker services\n• Wrote SQL reports");
    expect(splitBullets(joinBullets(bullets))).toEqual(bullets);
  });

  it.each([
    [["Built Python APIs", "Deployed Docker services"]],
    [["Led the team:", "shipped v2"]],
    [["- starts with a dash", "* starts with a star", "• starts with a glyph"]],
    [["Ends with a period.", "no period", "Also fine!"]],
  ])("join then split is stable for %j", (bullets) => {
    expect(splitBullets(joinBullets(bullets))).toEqual(bullets);
    expect(joinBullets(splitBullets(joinBullets(bullets)))).toBe(joinBullets(bullets));
  });

  it("drops empty bullets and flattens line breaks", () => {
    expect(joinBullets(["", "  "])).toBeNull();
    expect(joinBullets(["Built a\nmulti-line bullet", " ", "Next"])).toBe("• Built a multi-line bullet\n• Next");
  });

  it("round-trips projects with unpunctuated bullets", () => {
    const project = joinProject("Chatbot", ["Built NLP bot", "Deployed on AWS"]);
    expect(project).toBe("Chatbot\n• Built NLP bot\n• Deployed on AWS");
    expect(splitProject(project)).toEqual({ title: "Chatbot", bullets: ["Built NLP bot", "Deployed on AWS"] });
    expect(splitProject("Title\nA.\nB.")).toEqual({ title: "Title", bullets: ["A.", "B."] });
    expect(joinProject("Title", [])).toBe("Title");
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
    expect(next.projects.at(-1)).toBe("Recipe\n• Made site.");
  });

  it("adds a bullet to its parent job", () => {
    const next = addBack(profile(), item({ kind: "experience_bullet", content: "Three.", parent: { kind: "experience", title: "Eng – Acme" } }));
    expect(next.experience[0].description).toBe("• One.\n• Two.\n• Three.");
  });

  it("adds a bullet to a job whose bullets have no closing punctuation without merging them", () => {
    const base = { ...profile(), experience: [{ ...profile().experience[0], description: "• Built APIs\n• Ran jobs" }] };
    const next = addBack(base, item({ kind: "experience_bullet", content: "Wrote docs", parent: { kind: "experience", title: "Eng – Acme" } }));
    expect(splitBullets(next.experience[0].description)).toEqual(["Built APIs", "Ran jobs", "Wrote docs"]);
  });

  it("adds a bullet to its parent project", () => {
    const next = addBack(profile(), item({ kind: "project_bullet", content: "Added API.", parent: { kind: "project", title: "Chatbot" } }));
    expect(next.projects[0]).toBe("Chatbot\n• Built bot.\n• Added API.");
  });

  it("adds a skill to its category and a whole job", () => {
    const withSkill = addBack(profile(), item({ kind: "skill", content: "Docker", category: "tools" }));
    expect(withSkill.skills.tools).toEqual(["Docker"]);
    const entry = { title: "Barista", company: "Cafe", start_date: null, end_date: null, description: "• Made coffee\n• Ran till" };
    expect(addBack(profile(), item({ kind: "experience", entry })).experience.at(-1)).toEqual(entry);
  });

  it("brings back a job or project in the canonical marked form", () => {
    const entry = { title: "Barista", company: "Cafe", start_date: null, end_date: null, description: "Made coffee.\nRan till." };
    expect(addBack(profile(), item({ kind: "experience", entry })).experience.at(-1)?.description).toBe("• Made coffee.\n• Ran till.");
    expect(swapProject(profile(), 0, item({ kind: "project", content: "Old\nDid it." })).projects[0]).toBe("Old\n• Did it.");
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
    expect(next.experience[0].description).toBe("• One.\n• Two.\n• X.");
  });
});

describe("swapProject", () => {
  it("replaces the chosen project in place", () => {
    const next = swapProject(profile(), 1, item({ kind: "project", content: "Recipe\n• Made site\n• Ran it" }));
    expect(next.projects).toEqual(["Chatbot\nBuilt bot.", "Recipe\n• Made site\n• Ran it"]);
  });
});

it("builds stable DOM ids from warning paths", () => {
  expect(fieldDomId("experience[0].bullets[2]")).toBe("field-experience-0-bullets-2-");
});

describe("isPresent", () => {
  it("matches each kind the way the backend's _present does", () => {
    const p = profile();
    expect(isPresent(item({ kind: "project", content: "chatbot\nOther bullets." }), p)).toBe(true);
    expect(isPresent(item({ kind: "project", content: "Recipe\nMade it." }), p)).toBe(false);
    expect(isPresent(item({ kind: "experience_bullet", content: "  two. " }), p)).toBe(true);
    expect(isPresent(item({ kind: "project_bullet", content: "Wrote CLI." }), p)).toBe(true);
    expect(isPresent(item({ kind: "skill", content: "python" }), p)).toBe(true);
    expect(isPresent(item({ kind: "skill", content: "Rust" }), p)).toBe(false);
    expect(isPresent(item({ kind: "key_skill", content: "Python" }), p)).toBe(true);
    expect(isPresent(item({ kind: "certification", content: "AWS" }), p)).toBe(false);
    expect(isPresent(item({ kind: "experience", entry: { title: "Eng", company: "Acme", start_date: null, end_date: null, description: null } }), p)).toBe(true);
  });

  it("is false again once an added-back item is removed", () => {
    const recipe = item({ kind: "project", content: "Recipe\nMade it." });
    const added = addBack(profile(), recipe);
    expect(isPresent(recipe, added)).toBe(true);
    expect(isPresent(recipe, { ...added, projects: removeItem(added.projects, added.projects.length - 1) })).toBe(false);
  });
});
