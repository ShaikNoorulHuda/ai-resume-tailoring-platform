"use client";

import { UploadCloud } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { previewImport } from "@/lib/importFetch";
import type { ImportPreview } from "@/lib/types";

export function ImportUpload({ onPreview }: { onPreview: (file: File, preview: ImportPreview) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(file: File) {
    setError(null);
    setUploading(true);
    try {
      const { data, error: apiError } = await previewImport(file);
      if (!data) {
        setError(apiError?.message ?? "Couldn't read that file");
        return;
      }
      onPreview(file, data);
    } catch {
      setError("Couldn't reach the server — check your connection and try again");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) handleFile(file);
      }}
      className={`flex flex-col items-center justify-center gap-4 rounded-xl border-2 border-dashed p-10 text-center transition-colors sm:p-16 ${
        dragging ? "border-primary bg-primary/5" : "border-border"
      }`}
    >
      <UploadCloud className="h-10 w-10 text-muted-foreground" />
      <div>
        <p className="font-medium">Import External Jobs</p>
        <p className="text-sm text-muted-foreground">Drag & drop an Excel or CSV file — .xlsx / .csv</p>
      </div>
      <Button onClick={() => inputRef.current?.click()} disabled={uploading} variant="outline">
        {uploading ? "Reading..." : "Choose File"}
      </Button>
      <input
        ref={inputRef}
        type="file"
        accept=".xlsx,.csv"
        className="hidden"
        onChange={(e) => { const file = e.target.files?.[0]; if (file) handleFile(file); }}
      />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
