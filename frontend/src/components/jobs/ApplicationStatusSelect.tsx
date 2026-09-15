"use client";

import { useState } from "react";

import type { JobSummary } from "@/lib/types";

export const STATUS_LABELS: Record<string, string> = {
  applied: "Applied",
  interviewing: "Interviewing",
  rejected: "Rejected",
  offer: "Offer",
};

const OPTIONS = [
  { value: "", label: "Not applied" },
  { value: "applied", label: "Applied" },
  { value: "interviewing", label: "Interviewing" },
  { value: "rejected", label: "Rejected" },
  { value: "offer", label: "Offer" },
];

export function ApplicationStatusSelect({
  jobId,
  initialStatus,
}: {
  jobId: string;
  initialStatus: JobSummary["application_status"];
}) {
  const [status, setStatus] = useState(initialStatus ?? "");
  const [pending, setPending] = useState(false);

  async function handleChange(next: string) {
    setPending(true);
    const previous = status;
    setStatus(next);
    try {
      const res = await fetch(`/api/jobs/${jobId}/application`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next || null }),
      });
      if (!res.ok) setStatus(previous);
    } catch {
      setStatus(previous);
    } finally {
      setPending(false);
    }
  }

  return (
    <select
      value={status ?? ""}
      disabled={pending}
      onChange={(e) => handleChange(e.target.value)}
      className="h-7 rounded-lg border border-input bg-transparent px-2 text-xs"
      aria-label="Application status"
    >
      {OPTIONS.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}
