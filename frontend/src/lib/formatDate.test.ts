import { describe, expect, it } from "vitest";
import { formatDate, formatDateTime } from "./formatDate";

describe("formatDate", () => {
  it("formats a date identically regardless of runtime locale (the whole point -- pinned to en-GB)", () => {
    expect(formatDate("2026-09-16T10:00:00Z")).toBe("16/09/2026");
  });

  it("returns an empty string for null/undefined instead of throwing", () => {
    expect(formatDate(null)).toBe("");
    expect(formatDate(undefined)).toBe("");
  });
});

describe("formatDateTime", () => {
  it("formats a date+time identically regardless of runtime locale", () => {
    // Only assert the date portion is locale-pinned -- the time portion's
    // exact minute depends on the runner's local timezone offset, which
    // isn't what this test is guarding against (that's a real, separate
    // TZ concern, not the en-US-vs-en-GB formatting bug this guards).
    expect(formatDateTime("2026-09-16T10:00:00Z")).toContain("16/09/2026");
  });

  it("returns an empty string for null/undefined instead of throwing", () => {
    expect(formatDateTime(null)).toBe("");
    expect(formatDateTime(undefined)).toBe("");
  });
});
