import { describe, expect, it } from "vitest";

import type { ResumeProfile } from "@/lib/types";
import { cleanProfile, draftBullets, draftProject, writeDraftBullets, writeDraftProject } from "@/lib/versionDraft";
import { splitBullets } from "@/lib/versionProfile";

describe("version draft helpers", () => {
  it("keeps an empty bullet while editing", () => {
    const written = writeDraftBullets(["Built APIs.", ""]);
    expect(written).toBe("• Built APIs.\n• ");
    expect(draftBullets(written)).toEqual(["Built APIs.", ""]);
    expect(draftBullets(writeDraftBullets([""]))).toEqual([""]);
    expect(writeDraftBullets([])).toBeNull();
  });

  it("keeps a project's empty bullet and flattens typed newlines", () => {
    expect(writeDraftProject("Chatbot", ["Line\ntwo", ""])).toBe("Chatbot\n• Line two\n• ");
    expect(draftProject(writeDraftProject("Chatbot", ["Line\ntwo", ""]))).toEqual({ title: "Chatbot", bullets: ["Line two", ""] });
    expect(draftProject("Solo")).toEqual({ title: "Solo", bullets: [] });
  });

  it("cleans empty bullets and bullet markers for saving", () => {
    const profile = {
      experience: [{ title: "Eng", company: null, start_date: null, end_date: null, description: "• One.\n\n" }],
      projects: ["Chatbot\n- Did it.\n"],
    } as unknown as ResumeProfile;
    const cleaned = cleanProfile(profile);
    expect(cleaned.experience[0].description).toBe("• One.");
    expect(cleaned.projects).toEqual(["Chatbot\n• Did it."]);
  });

  it("edits and saves unpunctuated bullets as separate bullets", () => {
    const stored = {
      experience: [{ title: "Eng", company: null, start_date: null, end_date: null, description: "• Built Python APIs\n• Deployed Docker services" }],
      projects: ["Chatbot\n• Built bot\n• Shipped it"],
    } as unknown as ResumeProfile;
    const draft = cleanProfile(stored);
    expect(draft).toEqual(stored);
    const bullets = draftBullets(draft.experience[0].description);
    expect(bullets).toEqual(["Built Python APIs", "Deployed Docker services"]);
    expect(draftProject(draft.projects[0])).toEqual({ title: "Chatbot", bullets: ["Built bot", "Shipped it"] });

    const edited = { ...draft, experience: [{ ...draft.experience[0], description: writeDraftBullets([...bullets, "Wrote SQL reports"]) }] };
    expect(splitBullets(cleanProfile(edited).experience[0].description)).toEqual([
      "Built Python APIs", "Deployed Docker services", "Wrote SQL reports",
    ]);
  });

  it("keeps a typed leading glyph as bullet text", () => {
    expect(draftBullets(writeDraftBullets(["- dash", "•dot"]))).toEqual(["- dash", "•dot"]);
    expect(splitBullets(cleanProfile({
      experience: [{ title: "Eng", company: null, start_date: null, end_date: null, description: writeDraftBullets(["- dash"]) }],
      projects: [],
    } as unknown as ResumeProfile).experience[0].description)).toEqual(["- dash"]);
  });
});
