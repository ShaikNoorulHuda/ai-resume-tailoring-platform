import { describe, expect, it } from "vitest";

import { DEFAULT_JOB_FILTERS, hasLocallyFilteredDimension, jobFiltersToQueryString, parseJobFilters } from "./jobFilters";

describe("parseJobFilters", () => {
  it("defaults country to gb when absent", () => {
    const filters = parseJobFilters({});
    expect(filters.country).toBe("gb");
  });

  it("reads single-value fields", () => {
    const filters = parseJobFilters({ keywords: "Data Scientist", location: "London", salary_min: "40000" });
    expect(filters.keywords).toBe("Data Scientist");
    expect(filters.location).toBe("London");
    expect(filters.salary_min).toBe("40000");
  });

  it("reads repeated job_type values as an array", () => {
    const filters = parseJobFilters({ job_type: ["full_time", "contract"] });
    expect(filters.job_type).toEqual(["full_time", "contract"]);
  });

  it("wraps a single job_type value into a one-item array", () => {
    const filters = parseJobFilters({ job_type: "full_time" });
    expect(filters.job_type).toEqual(["full_time"]);
  });

  it("returns defaults for every field when given an empty object", () => {
    expect(parseJobFilters({})).toEqual(DEFAULT_JOB_FILTERS);
  });
});

describe("jobFiltersToQueryString", () => {
  it("omits empty fields", () => {
    expect(jobFiltersToQueryString(DEFAULT_JOB_FILTERS)).toBe("country=gb");
  });

  it("includes trimmed non-empty fields", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, keywords: "  Data Scientist  " });
    expect(qs).toContain("keywords=Data+Scientist");
  });

  it("appends repeated job_type params", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, job_type: ["full_time", "contract"] });
    const params = new URLSearchParams(qs);
    expect(params.getAll("job_type")).toEqual(["full_time", "contract"]);
  });

  it("omits an empty job_type entry", () => {
    const qs = jobFiltersToQueryString({ ...DEFAULT_JOB_FILTERS, job_type: ["full_time", "  "] });
    const params = new URLSearchParams(qs);
    expect(params.getAll("job_type")).toEqual(["full_time"]);
  });

  it("appends repeated params for every array-valued filter", () => {
    const qs = jobFiltersToQueryString({
      ...DEFAULT_JOB_FILTERS,
      locations: ["Manchester", "Leeds"],
      remote_types: ["remote", "hybrid"],
      experience_levels: ["senior"],
      companies: ["Acme"],
      skills: ["Python", "SQL"],
      industries: ["Fintech"],
    });
    const params = new URLSearchParams(qs);
    expect(params.getAll("locations")).toEqual(["Manchester", "Leeds"]);
    expect(params.getAll("remote_types")).toEqual(["remote", "hybrid"]);
    expect(params.getAll("experience_levels")).toEqual(["senior"]);
    expect(params.getAll("companies")).toEqual(["Acme"]);
    expect(params.getAll("skills")).toEqual(["Python", "SQL"]);
    expect(params.getAll("industries")).toEqual(["Fintech"]);
  });
});

describe("parseJobFilters round-trips array filters", () => {
  it("reads every new array-valued filter", () => {
    const filters = parseJobFilters({
      locations: ["Manchester"],
      remote_types: ["remote", "hybrid"],
      experience_levels: ["senior"],
      companies: ["Acme"],
      skills: ["Python"],
      industries: ["Fintech"],
    });
    expect(filters.locations).toEqual(["Manchester"]);
    expect(filters.remote_types).toEqual(["remote", "hybrid"]);
    expect(filters.experience_levels).toEqual(["senior"]);
    expect(filters.companies).toEqual(["Acme"]);
    expect(filters.skills).toEqual(["Python"]);
    expect(filters.industries).toEqual(["Fintech"]);
  });
});

describe("hasLocallyFilteredDimension", () => {
  it("is false when only provider-native filters are set", () => {
    expect(hasLocallyFilteredDimension({ ...DEFAULT_JOB_FILTERS, keywords: "engineer", location: "London" })).toBe(
      false
    );
  });

  it("is true when any provider-blind filter is set", () => {
    expect(hasLocallyFilteredDimension({ ...DEFAULT_JOB_FILTERS, remote_types: ["remote"] })).toBe(true);
    expect(hasLocallyFilteredDimension({ ...DEFAULT_JOB_FILTERS, skills: ["Python"] })).toBe(true);
  });
});
