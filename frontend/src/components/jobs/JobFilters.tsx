"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { jobFiltersToQueryString, type JobFilterState } from "@/lib/jobFilters";

const JOB_TYPES = [
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
  { value: "permanent", label: "Permanent" },
];

export function JobFilters({ initialFilters }: { initialFilters: JobFilterState }) {
  const router = useRouter();
  const [filters, setFilters] = useState(initialFilters);

  function apply(next: JobFilterState) {
    setFilters(next);
    const qs = jobFiltersToQueryString(next);
    router.push(`/jobs${qs ? `?${qs}` : ""}`);
  }

  function toggleJobType(value: string) {
    const job_type = filters.job_type.includes(value)
      ? filters.job_type.filter((t) => t !== value)
      : [...filters.job_type, value];
    apply({ ...filters, job_type });
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        apply(filters);
      }}
      className="flex flex-col gap-4 rounded-xl border border-border/60 p-6"
    >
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
          <Label htmlFor="jf-location">Location</Label>
          <Input
            id="jf-location"
            value={filters.location}
            onChange={(event) => setFilters({ ...filters, location: event.target.value })}
            placeholder="e.g. London"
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
          <Label htmlFor="jf-posted">Posted within (days)</Label>
          <Input
            id="jf-posted"
            type="number"
            value={filters.posted_within_days}
            onChange={(event) => setFilters({ ...filters, posted_within_days: event.target.value })}
          />
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {JOB_TYPES.map((type) => (
          <Button
            key={type.value}
            type="button"
            variant={filters.job_type.includes(type.value) ? "default" : "outline"}
            size="sm"
            onClick={() => toggleJobType(type.value)}
          >
            {type.label}
          </Button>
        ))}
      </div>

      <Button type="submit" className="w-fit">
        Search
      </Button>
    </form>
  );
}
