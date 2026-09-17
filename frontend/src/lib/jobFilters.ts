import type { SearchHistoryParams } from "./types";

export type JobFilterState = {
  keywords: string;
  location: string;
  /** Additional locations beyond `location` — fanned out and merged
   * server-side (app/core/job_search.py) since Adzuna's own API accepts
   * only one location per request. */
  locations: string[];
  country: string;
  salary_min: string;
  salary_max: string;
  job_type: string[];
  posted_within_days: string;
  /** Subset of: remote, hybrid, on_site. No native Adzuna parameter —
   * filtered against job.remote_type server-side, not in the browser. */
  remote_types: string[];
  /** Subset of: entry, senior, lead, principal — the real vocabulary
   * app/core/experience_level.py's keyword heuristic actually produces
   * (it never infers "mid", so this filter doesn't offer it either). */
  experience_levels: string[];
  companies: string[];
  skills: string[];
  industries: string[];
};

export const DEFAULT_JOB_FILTERS: JobFilterState = {
  keywords: "",
  location: "",
  locations: [],
  country: "gb",
  salary_min: "",
  salary_max: "",
  job_type: [],
  posted_within_days: "",
  remote_types: [],
  experience_levels: [],
  companies: [],
  skills: [],
  industries: [],
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

function allValues(value: string | string[] | undefined): string[] {
  if (value === undefined) return [];
  return Array.isArray(value) ? value : [value];
}

/**
 * Parses a Next.js server-component `searchParams` object back into filter
 * form state. Used both to hydrate <JobFilters> on load and to build the
 * backend query string for the initial server-rendered fetch.
 */
export function parseJobFilters(searchParams: Record<string, string | string[] | undefined>): JobFilterState {
  return {
    keywords: firstValue(searchParams.keywords),
    location: firstValue(searchParams.location),
    locations: allValues(searchParams.locations),
    country: firstValue(searchParams.country) || DEFAULT_JOB_FILTERS.country,
    salary_min: firstValue(searchParams.salary_min),
    salary_max: firstValue(searchParams.salary_max),
    job_type: allValues(searchParams.job_type),
    posted_within_days: firstValue(searchParams.posted_within_days),
    remote_types: allValues(searchParams.remote_types),
    experience_levels: allValues(searchParams.experience_levels),
    companies: allValues(searchParams.companies),
    skills: allValues(searchParams.skills),
    industries: allValues(searchParams.industries),
  };
}

/**
 * Builds a backend-ready query string (no leading "?") from filter state,
 * omitting any field left empty — matches what `GET /api/jobs/search`
 * accepts (`app/schemas/job.py`'s `JobSearchParams`).
 */
export function jobFiltersToQueryString(filters: JobFilterState): string {
  const params = new URLSearchParams();
  if (filters.keywords.trim()) params.set("keywords", filters.keywords.trim());
  if (filters.location.trim()) params.set("location", filters.location.trim());
  for (const loc of filters.locations) {
    if (loc.trim()) params.append("locations", loc.trim());
  }
  if (filters.country.trim()) params.set("country", filters.country.trim());
  if (filters.salary_min.trim()) params.set("salary_min", filters.salary_min.trim());
  if (filters.salary_max.trim()) params.set("salary_max", filters.salary_max.trim());
  for (const type of filters.job_type) {
    if (type.trim()) params.append("job_type", type.trim());
  }
  if (filters.posted_within_days.trim()) params.set("posted_within_days", filters.posted_within_days.trim());
  for (const value of filters.remote_types) {
    if (value.trim()) params.append("remote_types", value.trim());
  }
  for (const value of filters.experience_levels) {
    if (value.trim()) params.append("experience_levels", value.trim());
  }
  for (const value of filters.companies) {
    if (value.trim()) params.append("companies", value.trim());
  }
  for (const value of filters.skills) {
    if (value.trim()) params.append("skills", value.trim());
  }
  for (const value of filters.industries) {
    if (value.trim()) params.append("industries", value.trim());
  }
  return params.toString();
}

/**
 * Converts a Search History row's raw backend params (numbers/nulls, see
 * SearchHistoryParams) into form-state shape so a "re-run" link can reuse
 * jobFiltersToQueryString instead of a second query-string builder.
 */
export function searchHistoryParamsToFilterState(params: SearchHistoryParams): JobFilterState {
  return {
    keywords: params.keywords,
    location: params.location,
    locations: params.locations,
    country: params.country,
    salary_min: params.salary_min != null ? String(params.salary_min) : "",
    salary_max: params.salary_max != null ? String(params.salary_max) : "",
    job_type: params.job_type,
    posted_within_days: params.posted_within_days != null ? String(params.posted_within_days) : "",
    remote_types: params.remote_types,
    experience_levels: params.experience_levels,
    companies: params.companies,
    skills: params.skills,
    industries: params.industries,
  };
}

/** True when any active filter has no Adzuna query parameter and is
 * instead applied by app/core/job_search.py post-fetch — mirrors that
 * module's `needs_local_filtering`. Used only to decide UI copy (e.g. a
 * "results may be incomplete" note), never to change what gets sent. */
export function hasLocallyFilteredDimension(filters: JobFilterState): boolean {
  return (
    filters.remote_types.length > 0 ||
    filters.experience_levels.length > 0 ||
    filters.companies.length > 0 ||
    filters.skills.length > 0 ||
    filters.industries.length > 0
  );
}
