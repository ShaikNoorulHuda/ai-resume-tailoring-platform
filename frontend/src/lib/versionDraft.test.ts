import { describe, expect, it } from "vitest";

import type { ResumeProfile } from "@/lib/types";
import { cleanProfile, draftBullets, draftProject, writeDraftBullets, writeDraftProject } from "@/lib/versionDraft";

describe("version draft helpers", () => {
  it("keeps an empty bullet while editing", () => {
    const written = writeDraftBullets(["Built APIs.", ""]);
    expect(draftBullets(written)).toEqual(["Built APIs.", ""]);
    expect(draftBullets(writeDraftBullets([""]))).toEqual([""]);
    expect(writeDraftBullets([])).toBeNull();
  });

  it("keeps a project's empty bullet and flattens typed newlines", () => {
    expect(draftProject(writeDraftProject("Chatbot", ["Line\ntwo", ""]))).toEqual({ title: "Chatbot", bullets: ["Line two", ""] });
    expect(draftProject("Solo")).toEqual({ title: "Solo", bullets: [] });
  });

  it("cleans empty bullets and bullet markers for saving", () => {
    const profile = {
      experience: [{ title: "Eng", company: null, start_date: null, end_date: null, description: "• One.\n\n" }],
      projects: ["Chatbot\n- Did it.\n"],
    } as unknown as ResumeProfile;
    const cleaned = cleanProfile(profile);
    expect(cleaned.experience[0].description).toBe("One.");
    expect(cleaned.projects).toEqual(["Chatbot\nDid it."]);
  });
});
