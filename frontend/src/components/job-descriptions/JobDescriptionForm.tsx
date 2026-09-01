"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Mode = "paste" | "url";

export function JobDescriptionForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("paste");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const body: Record<string, string> = {};
      if (title.trim()) body.title = title.trim();
      if (mode === "paste") body.text = text;
      else body.url = url;

      const res = await fetch("/api/job-descriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        let message = "Couldn't save that job description";
        try {
          const responseBody = await res.json();
          message = responseBody.error?.message ?? message;
        } catch {
          // non-JSON error body — fall back to the generic message
        }
        setError(message);
        return;
      }
      setTitle("");
      setText("");
      setUrl("");
      router.refresh();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4 rounded-xl border border-border/60 p-6">
      <div className="flex gap-2">
        <Button type="button" variant={mode === "paste" ? "default" : "outline"} size="sm" onClick={() => setMode("paste")}>
          Paste text
        </Button>
        <Button type="button" variant={mode === "url" ? "default" : "outline"} size="sm" onClick={() => setMode("url")}>
          From a URL
        </Button>
      </div>

      <div className="flex flex-col gap-1.5">
        <Label htmlFor="jd-title">Title (optional)</Label>
        <Input id="jd-title" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Senior Backend Engineer at Acme" />
      </div>

      {mode === "paste" ? (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jd-text">Job description</Label>
          <textarea
            id="jd-text"
            required
            className="min-h-40 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
      ) : (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="jd-url">Job posting URL</Label>
          <Input
            id="jd-url"
            type="url"
            required
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://..."
          />
        </div>
      )}

      <Button type="submit" disabled={submitting} className="w-fit">
        {submitting ? "Saving..." : "Save job description"}
      </Button>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </form>
  );
}
