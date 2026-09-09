"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobSummary } from "@/lib/types";

/**
 * Bridges a Job into the existing Phase 2 tailor flow, which operates on a
 * JobDescription, not a Job. Creates one via the existing
 * POST /api/job-descriptions with {title, text: job.description} — no
 * `url`, so it's created with source="pasted" under the existing schema,
 * no backend change — then routes to the JD's detail page where the
 * tailor UI already lives.
 */
export function TailorResumeButton({ job }: { job: JobSummary }) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleClick() {
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/job-descriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: `${job.title} at ${job.company}`, text: job.description }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data?.id) {
        setError(body?.error?.message ?? "Couldn't start tailoring for this job");
        return;
      }
      router.push(`/job-descriptions/${body.data.id}`);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <Button onClick={handleClick} disabled={submitting}>
        {submitting ? "Preparing..." : "Tailor Resume"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
