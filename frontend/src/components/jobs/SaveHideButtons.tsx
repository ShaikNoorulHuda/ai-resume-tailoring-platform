"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobState } from "@/lib/types";

/**
 * Shared save/hide control, used standalone on the detail page and wrapped
 * inside <JobCard> on the dashboard/saved list. Optimistic: flips local
 * state immediately, rolls back on a failed request. `onStateChange` lets
 * a parent list remove the card from view (e.g. hiding a job on the
 * dashboard, or un-saving one on the saved list) — see JobCard/JobDashboardResults/SavedJobsList.
 */
export function SaveHideButtons({
  jobId,
  initialState,
  onStateChange,
}: {
  jobId: string;
  initialState: JobState;
  onStateChange?: (state: JobState) => void;
}) {
  const [state, setState] = useState<JobState>(initialState);
  const [pending, setPending] = useState(false);

  async function applyState(next: JobState) {
    const previous = state;
    setState(next);
    setPending(true);
    try {
      const res =
        next === null
          ? await fetch(`/api/jobs/${jobId}/state`, { method: "DELETE" })
          : await fetch(`/api/jobs/${jobId}/state`, {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ state: next }),
            });
      if (!res.ok) {
        setState(previous);
        return;
      }
      onStateChange?.(next);
    } catch {
      setState(previous);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex items-center gap-2">
      <Button
        variant={state === "saved" ? "default" : "outline"}
        size="sm"
        disabled={pending}
        onClick={() => applyState(state === "saved" ? null : "saved")}
      >
        {state === "saved" ? "Saved" : "Save"}
      </Button>
      <Button variant="outline" size="sm" disabled={pending} onClick={() => applyState("hidden")}>
        Hide
      </Button>
    </div>
  );
}
