import { describe, expect, it } from "vitest";

import { listFromFormText, listToFormText, skillsFromFormText, skillsToFormText } from "./resumeEditor";

describe("skillsToFormText / skillsFromFormText", () => {
  it("joins a category's skills with commas", () => {
    const skills = { programming: ["Python", "SQL"], data: [], cloud: [], ai_ml: [], databases: [], tools: [] };
    expect(skillsToFormText(skills, "programming")).toBe("Python, SQL");
    expect(skillsToFormText(skills, "cloud")).toBe("");
  });

  it("splits comma-separated text back into a trimmed array for one category, leaving others untouched", () => {
    const current = { programming: ["Python"], data: [], cloud: ["AWS"], ai_ml: [], databases: [], tools: [] };
    const updated = skillsFromFormText(current, "programming", "Python, SQL,  Rust");
    expect(updated.programming).toEqual(["Python", "SQL", "Rust"]);
    expect(updated.cloud).toEqual(["AWS"]);
  });
});

describe("listToFormText / listFromFormText", () => {
  it("joins items with newlines", () => {
    expect(listToFormText(["First cert", "Second cert"])).toBe("First cert\nSecond cert");
  });

  it("splits newline-separated text back into a trimmed, non-empty array", () => {
    expect(listFromFormText("First cert\n\nSecond cert\n  ")).toEqual(["First cert", "Second cert"]);
  });

  it("round-trips", () => {
    const items = ["Spanish (fluent)", "French (conversational)"];
    expect(listFromFormText(listToFormText(items))).toEqual(items);
  });
});
