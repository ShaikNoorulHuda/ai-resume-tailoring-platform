import { describe, expect, it } from "vitest";

import {
  DEFAULT_AUDIT_LOG_FILTERS,
  auditLogFiltersToQueryString,
  parseAuditLogFilters,
} from "./auditLogFilters";

describe("parseAuditLogFilters", () => {
  it("returns defaults for every field when given an empty object", () => {
    expect(parseAuditLogFilters({})).toEqual(DEFAULT_AUDIT_LOG_FILTERS);
  });

  it("parses all fields including page", () => {
    const filters = parseAuditLogFilters({
      actor: "u1",
      action: "login",
      from_: "2026-01-01",
      to: "2026-02-01",
      page: "2",
    });
    expect(filters).toEqual({ actor: "u1", action: "login", from_: "2026-01-01", to: "2026-02-01", page: "2" });
  });

  it("takes the first value when a param is duplicated", () => {
    expect(parseAuditLogFilters({ actor: ["u1", "u2"] })).toEqual({ ...DEFAULT_AUDIT_LOG_FILTERS, actor: "u1" });
  });
});

describe("auditLogFiltersToQueryString", () => {
  it("omits empty fields", () => {
    expect(auditLogFiltersToQueryString(DEFAULT_AUDIT_LOG_FILTERS)).toBe("");
  });

  it("includes only set fields", () => {
    const qs = auditLogFiltersToQueryString({ ...DEFAULT_AUDIT_LOG_FILTERS, actor: "u1", action: "login" });
    expect(qs).toBe("actor=u1&action=login");
  });

  it("sends the from filter on the wire as from_, matching the backend's aliased query param", () => {
    const qs = auditLogFiltersToQueryString({ ...DEFAULT_AUDIT_LOG_FILTERS, from_: "2026-01-01" });
    expect(qs).toBe("from_=2026-01-01");
  });

  it("passes page through unchanged (resetting page on filter change is the caller's job)", () => {
    const qs = auditLogFiltersToQueryString({ ...DEFAULT_AUDIT_LOG_FILTERS, page: "3" });
    expect(qs).toBe("page=3");
  });
});
