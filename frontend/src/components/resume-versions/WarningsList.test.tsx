import { describe, expect, it } from "vitest";

import { warningLabel } from "./WarningsList";

describe("warningLabel", () => {
  it("names fields the way the page labels them", () => {
    expect(warningLabel("experience[1].bullets[2]")).toBe("Work experience 2, bullet 3");
    expect(warningLabel("projects[0].title")).toBe("Project 1 title");
    expect(warningLabel("skills.ai_ml[3]")).toBe("Skills (ai ml)");
    expect(warningLabel("summary")).toBe("Summary");
  });
});
