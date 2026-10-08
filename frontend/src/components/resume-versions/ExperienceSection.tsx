"use client";

import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";

import { BulletListEditor } from "@/components/resume-versions/BulletListEditor";
import { focusOnShrink, ReviewSection, TextField, useHeadingFocus, useMoveFocus } from "@/components/resume-versions/ReviewSection";
import { Button } from "@/components/ui/button";
import type { ExperienceEntry } from "@/lib/types";
import { draftBullets, writeDraftBullets } from "@/lib/versionDraft";
import { moveItem, removeItem } from "@/lib/versionProfile";

export function ExperienceSection({
  experience, onChange,
}: { experience: ExperienceEntry[]; onChange: (next: ExperienceEntry[]) => void }) {
  const [ref, focus] = useHeadingFocus();
  const [listRef, move] = useMoveFocus(experience);

  function patch(i: number, change: Partial<ExperienceEntry>) {
    onChange(experience.map((e, j) => (j === i ? { ...e, ...change } : e)));
  }

  return (
    <ReviewSection title="Work experience" headingRef={ref}>
      {experience.length === 0 && (
        <p className="text-sm text-muted-foreground">No jobs in this version. Add one back from “Left out of this version” below.</p>
      )}
      <ol ref={listRef} className="flex flex-col gap-4">
        {experience.map((entry, i) => {
          const name = entry.title.trim() || `job ${i + 1}`;
          const bullets = draftBullets(entry.description);
          return (
            <li key={i} className="flex flex-col gap-3 rounded-lg border border-border/60 p-3 sm:p-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <TextField where={`experience[${i}].title`} label="Title" value={entry.title}
                  onChange={(v) => patch(i, { title: v })} />
                <TextField where={`experience[${i}].company`} label="Company" value={entry.company ?? ""}
                  onChange={(v) => patch(i, { company: v || null })} />
                <TextField where={`experience[${i}].start_date`} label="Start" value={entry.start_date ?? ""}
                  onChange={(v) => patch(i, { start_date: v || null })} />
                <TextField where={`experience[${i}].end_date`} label="End" value={entry.end_date ?? ""}
                  onChange={(v) => patch(i, { end_date: v || null })} />
              </div>
              <BulletListEditor
                bullets={bullets}
                idPrefix={`experience[${i}]`}
                label={name}
                onChange={focusOnShrink(bullets, (next) => patch(i, { description: writeDraftBullets(next) }), focus)}
              />
              <div className="flex flex-wrap items-center gap-1 border-t border-border/60 pt-2">
                <Button variant="ghost" size="icon" data-move="up" aria-label={`Move ${name} up`} disabled={i === 0}
                  onClick={() => move(i, -1, () => onChange(moveItem(experience, i, -1)))}>
                  <ArrowUp className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button variant="ghost" size="icon" data-move="down" aria-label={`Move ${name} down`} disabled={i === experience.length - 1}
                  onClick={() => move(i, 1, () => onChange(moveItem(experience, i, 1)))}>
                  <ArrowDown className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button variant="ghost" size="sm" className="ml-auto text-destructive" aria-label={`Remove job ${entry.title.trim() || i + 1}`}
                  onClick={() => {
                    onChange(removeItem(experience, i));
                    focus();
                  }}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove job
                </Button>
              </div>
            </li>
          );
        })}
      </ol>
    </ReviewSection>
  );
}
