import { describe, expect, it } from "vitest";

import { requiresSelfDisableConfirmation } from "./adminSelfActions";

describe("requiresSelfDisableConfirmation", () => {
  it("is true when the target is yourself and you are currently active", () => {
    expect(requiresSelfDisableConfirmation("u1", "u1", true)).toBe(true);
  });

  it("is false when the target is someone else, even if they're active", () => {
    expect(requiresSelfDisableConfirmation("u1", "u2", true)).toBe(false);
  });

  it("is false when re-enabling yourself (you're currently inactive)", () => {
    expect(requiresSelfDisableConfirmation("u1", "u1", false)).toBe(false);
  });

  it("is false when disabling someone else while inactive is irrelevant to you", () => {
    expect(requiresSelfDisableConfirmation("u2", "u1", false)).toBe(false);
  });
});
