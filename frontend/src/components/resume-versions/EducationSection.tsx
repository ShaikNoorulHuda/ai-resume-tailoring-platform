"use client";

import { ReviewSection, TextField, useHeadingFocus } from "@/components/resume-versions/ReviewSection";
import type { EducationEntry } from "@/lib/types";

// Education is always kept in a tailored version, so there is no add/remove here.
export function EducationSection({
  education, onChange,
}: { education: EducationEntry[]; onChange: (next: EducationEntry[]) => void }) {
  const [ref] = useHeadingFocus();

  function patch(i: number, change: Partial<EducationEntry>) {
    onChange(education.map((e, j) => (j === i ? { ...e, ...change } : e)));
  }

  return (
    <ReviewSection title="Education" headingRef={ref}>
      {education.length === 0 && <p className="text-sm text-muted-foreground">No education on your base resume.</p>}
      <ol className="flex flex-col gap-4">
        {education.map((entry, i) => (
          <li key={i} className="grid grid-cols-1 gap-3 rounded-lg border border-border/60 p-3 sm:grid-cols-2 sm:p-4">
            <TextField where={`education[${i}].degree`} label="Degree" value={entry.degree}
              onChange={(v) => patch(i, { degree: v })} />
            <TextField where={`education[${i}].institution`} label="Institution" value={entry.institution ?? ""}
              onChange={(v) => patch(i, { institution: v || null })} />
            <TextField where={`education[${i}].start_date`} label="Start" value={entry.start_date ?? ""}
              onChange={(v) => patch(i, { start_date: v || null })} />
            <TextField where={`education[${i}].end_date`} label="End" value={entry.end_date ?? ""}
              onChange={(v) => patch(i, { end_date: v || null })} />
          </li>
        ))}
      </ol>
    </ReviewSection>
  );
}
