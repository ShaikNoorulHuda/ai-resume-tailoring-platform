import { describe, expect, it } from "vitest";

import {
  DEFAULT_ADMIN_USER_FILTERS,
  adminUserFiltersToQueryString,
  parseAdminUserFilters,
} from "./adminUserFilters";

describe("parseAdminUserFilters", () => {
  it("returns defaults for every field when given an empty object", () => {
    expect(parseAdminUserFilters({})).toEqual(DEFAULT_ADMIN_USER_FILTERS);
  });

  it("reads role and is_active from single-value params", () => {
    const filters = parseAdminUserFilters({ role: "ADMIN", is_active: "false" });
    expect(filters).toEqual({ role: "ADMIN", is_active: "false" });
  });

  it("unwraps a repeated param to its first value", () => {
    const filters = parseAdminUserFilters({ role: ["ADMIN", "USER"] });
    expect(filters.role).toBe("ADMIN");
  });
});

describe("adminUserFiltersToQueryString", () => {
  it("omits both fields when left at their defaults", () => {
    expect(adminUserFiltersToQueryString(DEFAULT_ADMIN_USER_FILTERS)).toBe("");
  });

  it("includes role when set", () => {
    expect(adminUserFiltersToQueryString({ role: "ADMIN", is_active: "" })).toBe("role=ADMIN");
  });

  it("includes is_active when set", () => {
    expect(adminUserFiltersToQueryString({ role: "", is_active: "true" })).toBe("is_active=true");
  });

  it("includes both when set", () => {
    const qs = adminUserFiltersToQueryString({ role: "USER", is_active: "false" });
    expect(qs).toContain("role=USER");
    expect(qs).toContain("is_active=false");
  });
});
