import { describe, expect, it } from "vitest";
import { requiredFieldWarnings } from "./ColumnMappingForm";

describe("requiredFieldWarnings", () => {
  it("warns when title is unmapped", () => {
    const warnings = requiredFieldWarnings({ title: null, description: "JD" });
    expect(warnings).toContain("Job Title isn't mapped to any column — every row will be skipped.");
  });

  it("warns when description is unmapped", () => {
    const warnings = requiredFieldWarnings({ title: "Role", description: null });
    expect(warnings.some((w) => w.includes("Job Description"))).toBe(true);
  });

  it("has no warnings when both are mapped", () => {
    expect(requiredFieldWarnings({ title: "Role", description: "JD" })).toEqual([]);
  });
});
