"use client";

import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";

import { BulletListEditor } from "@/components/resume-versions/BulletListEditor";
import { focusOnShrink, ReviewSection, TextField, useHeadingFocus, useMoveFocus } from "@/components/resume-versions/ReviewSection";
import { Button } from "@/components/ui/button";
import { draftProject, writeDraftProject } from "@/lib/versionDraft";
import { moveItem, removeItem } from "@/lib/versionProfile";

export function ProjectsSection({ projects, onChange }: { projects: string[]; onChange: (next: string[]) => void }) {
  const [ref, focus] = useHeadingFocus();
  const [listRef, move] = useMoveFocus(projects);

  function write(i: number, title: string, bullets: string[]) {
    onChange(projects.map((p, j) => (j === i ? writeDraftProject(title, bullets) : p)));
  }

  return (
    <ReviewSection title="Projects" headingRef={ref}>
      {projects.length === 0 && <p className="text-sm text-muted-foreground">No projects in this version.</p>}
      <ol ref={listRef} className="flex flex-col gap-4">
        {projects.map((project, i) => {
          const { title, bullets } = draftProject(project);
          const name = title.trim() || `project ${i + 1}`;
          return (
            <li key={i} className="flex flex-col gap-3 rounded-lg border border-border/60 p-3 sm:p-4">
              <TextField where={`projects[${i}].title`} label="Project title" value={title}
                onChange={(v) => write(i, v, bullets)} />
              <BulletListEditor
                bullets={bullets}
                idPrefix={`projects[${i}]`}
                label={name}
                onChange={focusOnShrink(bullets, (next) => write(i, title, next), focus)}
              />
              <div className="flex flex-wrap items-center gap-1 border-t border-border/60 pt-2">
                <Button variant="ghost" size="icon" data-move="up" aria-label={`Move project ${name} up`} disabled={i === 0}
                  onClick={() => move(i, -1, () => onChange(moveItem(projects, i, -1)))}>
                  <ArrowUp className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button variant="ghost" size="icon" data-move="down" aria-label={`Move project ${name} down`} disabled={i === projects.length - 1}
                  onClick={() => move(i, 1, () => onChange(moveItem(projects, i, 1)))}>
                  <ArrowDown className="h-4 w-4" aria-hidden="true" />
                </Button>
                <Button variant="ghost" size="sm" className="ml-auto text-destructive" aria-label={`Remove project ${name}`}
                  onClick={() => {
                    onChange(removeItem(projects, i));
                    focus();
                  }}>
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Remove project
                </Button>
              </div>
            </li>
          );
        })}
      </ol>
    </ReviewSection>
  );
}
