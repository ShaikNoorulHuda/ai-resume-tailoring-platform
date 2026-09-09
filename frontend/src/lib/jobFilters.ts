export type JobFilterState = {
  keywords: string;
  location: string;
  country: string;
  salary_min: string;
  salary_max: string;
  job_type: string[];
  posted_within_days: string;
};

export const DEFAULT_JOB_FILTERS: JobFilterState = {
  keywords: "",
  location: "",
  country: "gb",
  salary_min: "",
  salary_max: "",
  job_type: [],
  posted_within_days: "",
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
    country: firstValue(searchParams.country) || DEFAULT_JOB_FILTERS.country,
    salary_min: firstValue(searchParams.salary_min),
    salary_max: firstValue(searchParams.salary_max),
    job_type: allValues(searchParams.job_type),
    posted_within_days: firstValue(searchParams.posted_within_days),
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
  if (filters.country.trim()) params.set("country", filters.country.trim());
  if (filters.salary_min.trim()) params.set("salary_min", filters.salary_min.trim());
  if (filters.salary_max.trim()) params.set("salary_max", filters.salary_max.trim());
  for (const type of filters.job_type) {
    if (type.trim()) params.append("job_type", type.trim());
  }
  if (filters.posted_within_days.trim()) params.set("posted_within_days", filters.posted_within_days.trim());
  return params.toString();
}
