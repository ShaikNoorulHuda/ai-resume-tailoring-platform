"use client";

import Link from "next/link";
import { useId, useState, type KeyboardEvent } from "react";

import type { PriorityBand, SkillGap, SkillGaps, SkillPathStop, UnanalysedJob } from "@/lib/types";
import { cn } from "@/lib/utils";

const BANDS: PriorityBand[] = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"];

// Same band colours as JobCard's priority badge.
function bandChipClass(band: PriorityBand): string {
  if (band === "Apply First") return "bg-red-500/10 text-red-600 dark:text-red-400";
  if (band === "Strong Match") return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400";
  if (band === "Consider") return "bg-amber-500/10 text-amber-600 dark:text-amber-400";
  return "bg-muted text-muted-foreground";
}

function BandChip({ band }: { band: PriorityBand }) {
  return <span className={cn("inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs", bandChipClass(band))}>{band}</span>;
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

type Props = { status: number; data: SkillGaps | null; errorMessage: string | null };

export function SkillPlanner({ status, data, errorMessage }: Props) {
  if (status === 409) return <NoResume />;
  if (status !== 200 || !data) return <LoadError message={errorMessage} />;
  if (data.hint) return <Empty hint={data.hint} />;
  // Jobs are in scope but none is analysed: zero bands and "no gaps" would
  // read as "nothing to learn", so ask for the analysis instead.
  if (data.jobs_considered === 0 && data.jobs_unanalysed.length > 0) {
    return <AwaitingAnalysis jobs={data.jobs_unanalysed} />;
  }
  return <Planner data={data} />;
}

function AwaitingAnalysis({ jobs }: { jobs: UnanalysedJob[] }) {
  return (
    <div className="flex flex-col gap-4">
      <section className="flex flex-col items-start gap-2 rounded-lg border border-border/60 p-6">
        <p className="text-lg font-medium">If you learned one more skill, which jobs would move?</p>
        <h2 className="text-base font-semibold">Analyse these jobs first</h2>
        <p className="text-sm text-muted-foreground">
          The planner only scores analysed jobs, and none of yours is analysed yet.
        </p>
      </section>
      <Unanalysed jobs={jobs} standalone />
    </div>
  );
}

function NoResume() {
  return (
    <section className="flex flex-col items-start gap-3 rounded-lg border border-border/60 p-6">
      <h2 className="text-lg font-medium">Upload or build your resume first</h2>
      <p className="text-sm text-muted-foreground">
        The planner re-scores your saved jobs against your resume, so it needs one to start from.
      </p>
      <Link href="/resume" className="text-sm font-medium text-primary hover:underline">
        Go to My Resume
      </Link>
    </section>
  );
}

function LoadError({ message }: { message: string | null }) {
  return (
    <div role="alert" className="rounded-lg border border-border/60 p-6 text-sm">
      <p className="font-medium">Couldn&apos;t load the skill planner.</p>
      {message && <p className="mt-1 text-muted-foreground">{message}</p>}
      <Link href="/skill-planner" className="mt-3 inline-block font-medium text-primary hover:underline">
        Try again
      </Link>
    </div>
  );
}

function Empty({ hint }: { hint: string }) {
  return (
    <section className="flex flex-col items-start gap-3 rounded-lg border border-border/60 p-6">
      <p className="text-lg font-medium">If you learned one more skill, which jobs would move?</p>
      <p className="text-sm text-muted-foreground">{hint}</p>
      <div className="flex flex-wrap gap-4 text-sm">
        <Link href="/jobs" className="font-medium text-primary hover:underline">Find jobs</Link>
        <Link href="/job-descriptions" className="font-medium text-primary hover:underline">Paste a job description</Link>
      </div>
    </section>
  );
}

function Planner({ data }: { data: SkillGaps }) {
  const [selectedKey, setSelectedKey] = useState<string | null>(data.skills[0]?.key ?? null);
  const selected = data.skills.find((s) => s.key === selectedKey) ?? data.skills[0] ?? null;

  return (
    <div className="flex flex-col gap-8">
      <section>
        <p className="text-lg font-medium">If you learned one more skill, which jobs would move?</p>
        <p className="mt-1 text-sm text-muted-foreground">
          {`Today, across your ${plural(data.jobs_considered, "analysed job", "analysed jobs")}:`}
        </p>
        <dl className="mt-3 flex flex-wrap gap-2">
          {BANDS.map((band) => (
            <div key={band} className="flex items-center gap-2 rounded-lg border border-border/60 px-3 py-2">
              <dt><BandChip band={band} /></dt>
              <dd className="text-sm font-semibold tabular-nums">{data.current_bands[band]}</dd>
            </div>
          ))}
        </dl>
        {data.capped && (
          <p className="mt-2 text-xs text-muted-foreground">{`Showing your ${data.cap} most recently updated jobs.`}</p>
        )}
      </section>

      {data.skills.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          None of your analysed jobs asks for a skill your resume doesn&apos;t already list.
        </p>
      ) : (
        <>
          <PathStrip path={data.path} />
          <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <SkillList skills={data.skills} selectedKey={selected?.key ?? null} onSelect={setSelectedKey} />
            {selected && <SkillDetail skill={selected} />}
          </div>
        </>
      )}

      <Unanalysed jobs={data.jobs_unanalysed} />

      <p className="text-xs text-muted-foreground">
        Every number here is a what-if: the same matcher re-scores each job as if your resume listed the skill. Nothing
        on this page changes your resume or profile.
      </p>
    </div>
  );
}

function SkillList({
  skills,
  selectedKey,
  onSelect,
}: {
  skills: SkillGap[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
}) {
  const id = useId();
  // jobs_to_strong also counts jobs that don't ask for the skill, so it can exceed jobs_asking.
  const max = Math.max(1, ...skills.map((s) => Math.max(s.jobs_asking, s.jobs_to_strong)));
  const index = Math.max(0, skills.findIndex((s) => s.key === selectedKey));

  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    const next =
      event.key === "ArrowDown" ? Math.min(skills.length - 1, index + 1)
      : event.key === "ArrowUp" ? Math.max(0, index - 1)
      : event.key === "Home" ? 0
      : event.key === "End" ? skills.length - 1
      : null;
    if (next === null) return;
    event.preventDefault();
    onSelect(skills[next].key);
    document.getElementById(`${id}-option-${next}`)?.scrollIntoView?.({ block: "nearest" });
  }

  return (
    <section>
      <h2 id={`${id}-heading`} className="text-base font-semibold">Skills your jobs ask for</h2>
      <p className="mb-3 text-xs text-muted-foreground">
        Dark bar: jobs that would reach Strong Match. Light bar: jobs that ask for the skill.
      </p>
      <ul
        role="listbox"
        tabIndex={0}
        aria-labelledby={`${id}-heading`}
        aria-activedescendant={`${id}-option-${index}`}
        onKeyDown={onKeyDown}
        className="flex flex-col gap-1 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {skills.map((s, i) => (
          <li
            key={s.key}
            id={`${id}-option-${i}`}
            role="option"
            aria-selected={i === index}
            onClick={() => onSelect(s.key)}
            className={cn(
              "cursor-pointer rounded-md border-l-4 px-3 py-2",
              i === index ? "border-primary bg-accent" : "border-transparent hover:bg-muted/60",
            )}
          >
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{s.skill}</span>
              <span className="text-xs tabular-nums text-muted-foreground">
                {`${s.jobs_to_strong} would reach Strong Match · ${s.jobs_asking} ask for it`}
              </span>
            </div>
            <div className="relative mt-1.5 h-2 rounded-full bg-muted" aria-hidden="true">
              <div data-bar="asking" className="absolute inset-y-0 left-0 rounded-full bg-primary/25" style={{ width: `${(s.jobs_asking / max) * 100}%` }} />
              <div data-bar="strong" className="absolute inset-y-0 left-0 rounded-full bg-primary" style={{ width: `${(s.jobs_to_strong / max) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function SkillDetail({ skill }: { skill: SkillGap }) {
  return (
    <section aria-live="polite" className="flex flex-col gap-4 rounded-lg border border-border/60 p-4">
      <div>
        <h2 className="text-base font-semibold">{`If you learned ${skill.skill}`}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {`${plural(skill.jobs_to_strong, "job", "jobs")} would move up to Strong Match or higher and ` +
            `${plural(skill.jobs_to_apply_first, "job", "jobs")} to Apply First. The ` +
            `${plural(skill.jobs_asking, "job", "jobs")} that ask for it would gain ${skill.avg_gain} points on average.`}
        </p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">{`Band moves if you learned ${skill.skill}`}</caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="py-1 pr-3 font-medium">Job</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Now</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Would be</th>
              <th scope="col" className="py-1 font-medium">Band</th>
            </tr>
          </thead>
          <tbody>
            {skill.band_moves.map((m) => (
              <tr key={m.job_id} className="border-t border-border/60">
                <td className="py-2 pr-3">
                  <Link href={m.url} className="font-medium hover:underline">{m.title}</Link>
                  {m.company && <span className="block text-xs text-muted-foreground">{m.company}</span>}
                </td>
                <td className="py-2 pr-3 text-right tabular-nums">{m.before}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{m.after}</td>
                <td className="py-2">
                  <span className="flex flex-wrap items-center gap-1">
                    <BandChip band={m.from} />
                    {m.from !== m.to && (
                      <>
                        <span aria-hidden="true">→</span>
                        <span className="sr-only">would become</span>
                        <BandChip band={m.to} />
                      </>
                    )}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {skill.ad_wording.length > 0 && (
        <div>
          <h3 className="text-xs font-medium text-muted-foreground">How the ads put it</h3>
          <ul className="mt-1 flex flex-col gap-1">
            {skill.ad_wording.map((wording, i) => (
              <li key={`${i}-${wording}`} className="text-sm italic">
                <q>{wording}</q>
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="text-sm">
        <Link href="/resume#skill-evidence" className="font-medium text-primary hover:underline">
          I already have this
        </Link>
        <span className="text-muted-foreground">
          {" "}— add it to Skills on your resume, then tick where you used it in Skill evidence. The match score
          counts your Skills list; a skill you list or confirm there is never suggested here.
        </span>
      </p>
    </section>
  );
}

function PathStrip({ path }: { path: SkillPathStop[] }) {
  if (path.length === 0) {
    return <p className="text-sm text-muted-foreground">No single skill would move any of these jobs into a higher band.</p>;
  }
  return (
    <section>
      <h2 className="text-base font-semibold">If you learned them in this order</h2>
      <p className="text-xs text-muted-foreground">
        Picked one at a time, after the stops before it: among skills that would move any job up a band, each stop is
        the skill that would lift the most jobs to Strong Match, with ties going to the bigger average score gain.
      </p>
      <ol aria-label="Suggested learning path" className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-start sm:gap-0">
        {path.map((stop, i) => (
          <li key={stop.skill} className="relative flex items-start gap-3 sm:flex-1 sm:flex-col sm:items-center sm:text-center">
            {i < path.length - 1 && (
              <span
                aria-hidden="true"
                className="absolute left-3 top-6 h-[calc(100%-0.5rem)] w-0.5 bg-border sm:left-1/2 sm:top-3 sm:h-0.5 sm:w-full"
              />
            )}
            <span
              aria-hidden="true"
              className="relative z-10 flex size-6 shrink-0 items-center justify-center rounded-full border-2 border-primary bg-background text-xs font-semibold"
            >
              {i + 1}
            </span>
            <div className="sm:mt-2">
              <p className="text-sm font-medium">{stop.skill}</p>
              <p className="text-xs text-muted-foreground">
                {`+${plural(stop.new_strong, "job", "jobs")} at Strong Match · ${stop.cumulative_strong} in total`}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Unanalysed({ jobs, standalone = false }: { jobs: UnanalysedJob[]; standalone?: boolean }) {
  if (jobs.length === 0) return null;
  return (
    <section className="rounded-lg border border-border/60 p-4">
      <h2 className="text-sm font-semibold">{`${plural(jobs.length, "job", "jobs")} not analysed yet`}</h2>
      <p className="mt-1 text-xs text-muted-foreground">
        {standalone ? "Open one to analyse it, then come back." : "They aren't scored above. Open one to analyse it, then come back."}
      </p>
      <ul className="mt-2 flex flex-col gap-1 text-sm">
        {jobs.map((job) => (
          <li key={job.id}>
            <Link href={job.analyse_url} className="text-primary hover:underline">{`Analyse “${job.title}”`}</Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
