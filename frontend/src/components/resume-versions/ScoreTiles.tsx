import { AlertTriangle } from "lucide-react";

// Stat tiles for the review header. Match and ATS are ratios against a fixed
// ceiling (100), so each gets a thin same-hue meter under its number; the
// number itself stays in text ink, never the mark colour. Scores always come
// from the server (rescored on save) -- nothing here computes them.

function Meter({ value }: { value: number }) {
  const width = Math.max(0, Math.min(100, value));
  return (
    <span aria-hidden="true" className="mt-1 block h-1 w-full overflow-hidden rounded-full bg-primary/15">
      <span className="block h-full rounded-full bg-primary transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${width}%` }} />
    </span>
  );
}

const tile = "flex min-w-[5.5rem] flex-col rounded-lg border border-border/60 px-3 py-1.5";

export function ScoreTiles({ match, ats, pageCount }: { match: number; ats: number; pageCount: number | null }) {
  return (
    <div className="flex flex-wrap items-stretch gap-2" aria-label="Scores for this version" role="group">
      <p className={tile}>
        <span className="text-xs text-muted-foreground">Match</span>{" "}
        <span className="text-lg font-semibold tabular-nums leading-tight">{match}%</span>
        <Meter value={match} />
      </p>
      <p className={tile}>
        <span className="text-xs text-muted-foreground">ATS</span>{" "}
        <span className="text-lg font-semibold tabular-nums leading-tight">{ats}/100</span>
        <Meter value={ats} />
      </p>
      {pageCount != null && pageCount <= 2 && (
        <p className={tile}>
          <span className="text-xs text-muted-foreground">Length</span>{" "}
          <span className="text-lg font-semibold tabular-nums leading-tight">
            {pageCount} {pageCount === 1 ? "page" : "pages"}
          </span>
        </p>
      )}
      {pageCount != null && pageCount > 2 && (
        <p className="flex max-w-xs items-start gap-1.5 self-center text-sm font-medium text-amber-700 dark:text-amber-300">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{`${pageCount} pages — over the 2-page target, remove something`}</span>
        </p>
      )}
    </div>
  );
}
