export function PdfPreviewPane({ versionId, stamp, updating }: { versionId: string; stamp: string; updating: boolean }) {
  const src = `/api/resume-versions/${versionId}/pdf?inline=1&t=${encodeURIComponent(stamp)}`;
  return (
    <div className="flex flex-col gap-2">
      <div className="relative overflow-hidden rounded-lg border border-border/60 bg-muted/30">
        <iframe key={src} title="Resume PDF preview" src={src} className="aspect-[1/1.414] min-h-[70vh] w-full" />
        {updating && (
          <div className="absolute inset-0 flex items-center justify-center bg-background/70 text-sm" role="status">
            Updating preview…
          </div>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        Preview not showing?{" "}
        <a href={`/api/resume-versions/${versionId}/pdf`} className="underline focus-visible:outline-2 focus-visible:outline-primary">
          Download the PDF instead
        </a>
      </p>
    </div>
  );
}
