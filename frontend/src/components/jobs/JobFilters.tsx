"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TagInput } from "@/components/jobs/TagInput";
import { hasLocallyFilteredDimension, jobFiltersToQueryString, type JobFilterState } from "@/lib/jobFilters";
import { useIsDesktop } from "@/lib/useIsDesktop";

const JOB_TYPES = [
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
  { value: "permanent", label: "Permanent" },
];

const REMOTE_TYPES = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "on_site", label: "On-site" },
];

// Matches app/core/experience_level.py's actual keyword-heuristic output
// values -- that heuristic deliberately never infers "mid" (no reliable
// keyword for it), so this filter doesn't offer a value the backend can
// never produce.
const EXPERIENCE_LEVELS = [
  { value: "entry", label: "Entry-level" },
  { value: "senior", label: "Senior" },
  { value: "lead", label: "Lead" },
  { value: "principal", label: "Principal" },
];

const DATE_POSTED_OPTIONS = [
  { value: "", label: "Any time" },
  { value: "1", label: "Past 24 hours" },
  { value: "3", label: "Past 3 days" },
  { value: "7", label: "Past 7 days" },
  { value: "14", label: "Past 14 days" },
  { value: "30", label: "Past 30 days" },
];

// Mirrors app/core/job_provider.py's SUPPORTED_COUNTRIES / _CURRENCY_BY_COUNTRY
// keys -- keep in sync if that set ever changes.
const COUNTRY_OPTIONS = [
  { value: "gb", label: "United Kingdom (GBP)" },
  { value: "us", label: "United States (USD)" },
  { value: "ca", label: "Canada (CAD)" },
  { value: "au", label: "Australia (AUD)" },
  { value: "de", label: "Germany (EUR)" },
  { value: "fr", label: "France (EUR)" },
  { value: "es", label: "Spain (EUR)" },
  { value: "it", label: "Italy (EUR)" },
  { value: "nl", label: "Netherlands (EUR)" },
  { value: "at", label: "Austria (EUR)" },
  { value: "ch", label: "Switzerland (CHF)" },
  { value: "in", label: "India (INR)" },
  { value: "sg", label: "Singapore (SGD)" },
  { value: "nz", label: "New Zealand (NZD)" },
  { value: "pl", label: "Poland (PLN)" },
  { value: "mx", label: "Mexico (MXN)" },
  { value: "br", label: "Brazil (BRL)" },
  { value: "za", label: "South Africa (ZAR)" },
];

const selectClassName =
  "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2.5 py-1 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30";

function countActiveFilters(filters: JobFilterState): number {
  let count = 0;
  if (filters.keywords.trim()) count += 1;
  if (filters.location.trim()) count += 1;
  count += filters.locations.length;
  if (filters.salary_min.trim()) count += 1;
  if (filters.salary_max.trim()) count += 1;
  if (filters.posted_within_days.trim()) count += 1;
  count += filters.remote_types.length;
  count += filters.job_type.length;
  count += filters.experience_levels.length;
  count += filters.companies.length;
  count += filters.skills.length;
  count += filters.industries.length;
  return count;
}

export function JobFilters({ initialFilters }: { initialFilters: JobFilterState }) {
  const router = useRouter();
  const isDesktop = useIsDesktop();
  const [isPending, startTransition] = useTransition();
  const [filters, setFilters] = useState(initialFilters);
  const [mobileOpen, setMobileOpen] = useState(false);

  function apply(event: React.FormEvent) {
    event.preventDefault();
    const qs = jobFiltersToQueryString(filters);
    setMobileOpen(false);
    startTransition(() => {
      router.push(`/jobs${qs ? `?${qs}` : ""}`);
    });
  }

  function toggle(field: "job_type" | "remote_types" | "experience_levels", value: string) {
    setFilters((current) => ({
      ...current,
      [field]: current[field].includes(value)
        ? current[field].filter((v) => v !== value)
        : [...current[field], value],
    }));
  }

  const form = (
    <form onSubmit={apply} className="flex flex-col gap-5 rounded-xl border border-border/60 p-4 sm:p-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-keywords">Keywords</Label>
          <Input
            id="jf-keywords"
            value={filters.keywords}
            onChange={(event) => setFilters({ ...filters, keywords: event.target.value })}
            placeholder="e.g. Data Scientist"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-country">Country</Label>
          <select
            id="jf-country"
            className={selectClassName}
            value={filters.country}
            onChange={(event) => setFilters({ ...filters, country: event.target.value })}
          >
            {COUNTRY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-location">Location</Label>
          <Input
            id="jf-location"
            value={filters.location}
            onChange={(event) => setFilters({ ...filters, location: event.target.value })}
            placeholder="e.g. London"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-locations">Additional locations</Label>
          <TagInput
            id="jf-locations"
            values={filters.locations}
            onChange={(locations) => setFilters({ ...filters, locations })}
            placeholder="Press Enter to add another city/region"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-salary-min">Min salary</Label>
          <Input
            id="jf-salary-min"
            type="number"
            value={filters.salary_min}
            onChange={(event) => setFilters({ ...filters, salary_min: event.target.value })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-salary-max">Max salary</Label>
          <Input
            id="jf-salary-max"
            type="number"
            value={filters.salary_max}
            onChange={(event) => setFilters({ ...filters, salary_max: event.target.value })}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-posted">Date posted</Label>
          <select
            id="jf-posted"
            className={selectClassName}
            value={filters.posted_within_days}
            onChange={(event) => setFilters({ ...filters, posted_within_days: event.target.value })}
          >
            {DATE_POSTED_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Remote</Label>
        <div className="flex flex-wrap gap-2">
          {REMOTE_TYPES.map((type) => (
            <Button
              key={type.value}
              type="button"
              variant={filters.remote_types.includes(type.value) ? "default" : "outline"}
              size="sm"
              onClick={() => toggle("remote_types", type.value)}
            >
              {type.label}
            </Button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Employment type</Label>
        <div className="flex flex-wrap gap-2">
          {JOB_TYPES.map((type) => (
            <Button
              key={type.value}
              type="button"
              variant={filters.job_type.includes(type.value) ? "default" : "outline"}
              size="sm"
              onClick={() => toggle("job_type", type.value)}
            >
              {type.label}
            </Button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label>Experience level</Label>
        <div className="flex flex-wrap gap-2">
          {EXPERIENCE_LEVELS.map((level) => (
            <Button
              key={level.value}
              type="button"
              variant={filters.experience_levels.includes(level.value) ? "default" : "outline"}
              size="sm"
              onClick={() => toggle("experience_levels", level.value)}
            >
              {level.label}
            </Button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-companies">Company</Label>
          <TagInput
            id="jf-companies"
            values={filters.companies}
            onChange={(companies) => setFilters({ ...filters, companies })}
            placeholder="e.g. Acme"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-skills">Skills</Label>
          <TagInput
            id="jf-skills"
            values={filters.skills}
            onChange={(skills) => setFilters({ ...filters, skills })}
            placeholder="e.g. Python"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jf-industries">Industry</Label>
          <TagInput
            id="jf-industries"
            values={filters.industries}
            onChange={(industries) => setFilters({ ...filters, industries })}
            placeholder="e.g. Fintech"
          />
        </div>
      </div>

      {hasLocallyFilteredDimension(filters) && (
        <p className="text-xs text-muted-foreground">
          Remote, experience level, company, skills, and industry aren&apos;t search fields Adzuna supports directly
          — they&apos;re matched against a bounded set of the freshest results rather than the entire corpus.
        </p>
      )}

      <div>
        <Button type="submit" disabled={isPending}>
          {isPending ? "Searching…" : "Search"}
        </Button>
      </div>
    </form>
  );

  if (isDesktop) {
    return form;
  }

  // Mobile: the same form, never mounted twice at once -- it lives inside
  // a drawer triggered by this button rather than permanently taking up
  // page width the way the desktop layout does.
  const activeCount = countActiveFilters(filters);
  return (
    <>
      <Button type="button" variant="outline" className="w-full" onClick={() => setMobileOpen(true)}>
        Filters{activeCount > 0 ? ` (${activeCount})` : ""}
      </Button>
      <Dialog open={mobileOpen} onOpenChange={setMobileOpen}>
        <DialogContent className="max-h-[85vh] w-[calc(100%-2rem)] max-w-md overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Filters</DialogTitle>
          </DialogHeader>
          {form}
        </DialogContent>
      </Dialog>
    </>
  );
}
