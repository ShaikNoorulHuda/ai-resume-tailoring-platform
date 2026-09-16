"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDate } from "@/lib/formatDate";

export function TargetCareerFitTile({
  targetRole,
  score,
  computedAt,
}: {
  targetRole: string | null;
  score: number | null;
  computedAt: string | null;
}) {
  const [computing, setComputing] = useState(false);
  const [current, setCurrent] = useState(score);

  async function handleCompute() {
    setComputing(true);
    try {
      const res = await fetch("/api/profile/target-career-fit", { method: "POST" });
      const body = await res.json();
      if (res.ok) setCurrent(body.data.score);
    } finally {
      setComputing(false);
    }
  }

  if (!targetRole) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm text-muted-foreground">Target Career Fit</CardTitle>
      </CardHeader>
      <CardContent>
        {current !== null ? (
          <>
            <p className="text-3xl font-semibold">
              {current}% fit for {targetRole}
            </p>
            <p className="text-xs text-muted-foreground">
              A general-role estimate, not tied to any specific posting.
              {computedAt && ` Last updated ${formatDate(computedAt)}.`}
            </p>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Not yet computed for {targetRole}.</p>
        )}
        <Button size="sm" variant="outline" className="mt-3" onClick={handleCompute} disabled={computing}>
          {computing ? "Computing..." : "Recompute"}
        </Button>
      </CardContent>
    </Card>
  );
}
