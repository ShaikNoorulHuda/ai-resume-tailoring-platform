"use client";

import { AlertTriangle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";

export function DeleteAccountSection() {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleConfirmedDelete() {
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch("/api/auth/deactivate", { method: "POST" });
      if (!res.ok) {
        const body = await res.json();
        setError(body.error?.message ?? "Couldn't delete account");
        return;
      }
      router.push("/");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  if (!confirming) {
    return (
      <Button variant="destructive" onClick={() => setConfirming(true)} className="self-start">
        Delete account
      </Button>
    );
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-4">
      <p className="flex items-center gap-1.5 text-sm font-medium text-destructive">
        <AlertTriangle className="size-4 shrink-0" />
        Are you sure? This signs you out immediately.
      </p>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="flex gap-3">
        <Button variant="destructive" onClick={handleConfirmedDelete} disabled={submitting}>
          {submitting ? "Deleting..." : "Yes, delete my account"}
        </Button>
        <Button variant="outline" onClick={() => setConfirming(false)} disabled={submitting}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
