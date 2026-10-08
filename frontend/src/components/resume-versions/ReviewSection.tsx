"use client";

import { useCallback, useEffect, useRef, type ReactNode, type RefObject } from "react";

import { ChipListEditor } from "@/components/resume-versions/ChipListEditor";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { fieldDomId } from "@/lib/versionProfile";

/** A ref for a section's <h2> plus a stable function that moves focus to it
 * (used after something in the section is deleted, so keyboard and screen
 * reader users are not dropped onto <body> when the focused button unmounts). */
export function useHeadingFocus(): [RefObject<HTMLHeadingElement | null>, () => void] {
  const ref = useRef<HTMLHeadingElement>(null);
  const focus = useCallback(() => ref.current?.focus(), []);
  return [ref, focus];
}

/** Cards are keyed by position, so after a Move up/down the focused button
 * would stay in the old slot — now another card's — and a second press would
 * move the wrong card. `move` remembers where the card went; once `items`
 * re-renders, focus lands on that card's move button (same direction, or the
 * other one at the end of the list). Move buttons carry data-move="up|down". */
export function useMoveFocus(items: unknown[]) {
  const listRef = useRef<HTMLOListElement>(null);
  const pending = useRef<{ index: number; dir: "up" | "down" } | null>(null);
  useEffect(() => {
    const target = pending.current;
    pending.current = null;
    if (!target) return;
    const buttons = [...(listRef.current?.children[target.index]?.querySelectorAll<HTMLButtonElement>("button[data-move]") ?? [])];
    (buttons.find((b) => b.dataset.move === target.dir && !b.disabled) ?? buttons.find((b) => !b.disabled))?.focus();
  }, [items]);
  const move = useCallback((index: number, delta: -1 | 1, apply: () => void) => {
    pending.current = { index: index + delta, dir: delta < 0 ? "up" : "down" };
    apply();
  }, []);
  return [listRef, move] as const;
}

/** Wraps a list onChange so that a shorter list (an item was deleted) moves focus to the heading. */
export function focusOnShrink<T>(prev: T[], onChange: (next: T[]) => void, focus: () => void) {
  return (next: T[]) => {
    onChange(next);
    if (next.length < prev.length) focus();
  };
}

export function ReviewSection({
  title, headingRef, description, children,
}: {
  title: string;
  headingRef: RefObject<HTMLHeadingElement | null>;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-3 border-t border-border/60 pt-6 first:border-t-0 first:pt-0">
      <div className="flex flex-col gap-1">
        <h2
          ref={headingRef}
          tabIndex={-1}
          className="scroll-mt-40 text-base font-semibold text-balance focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {title}
        </h2>
        {description && <p className="text-sm text-pretty text-muted-foreground">{description}</p>}
      </div>
      {children}
    </section>
  );
}

/** A labelled single-line text input whose id matches the backend's warning `where` path. */
export function TextField({
  where, label, value, onChange, className,
}: { where: string; label: string; value: string; onChange: (value: string) => void; className?: string }) {
  const id = fieldDomId(where);
  return (
    <div className={`flex min-w-0 flex-col gap-1.5 ${className ?? ""}`}>
      <Label htmlFor={id} className="text-xs text-muted-foreground">{label}</Label>
      <Input id={id} name={where} autoComplete="off" value={value} onChange={(e) => onChange(e.target.value)} className="scroll-mt-40" />
    </div>
  );
}

/** A heading + ChipListEditor, focusing the heading when a chip is removed. */
export function ChipSection({
  title, items, onChange, idPrefix, description,
}: { title: string; items: string[]; onChange: (next: string[]) => void; idPrefix: string; description?: ReactNode }) {
  const [ref, focus] = useHeadingFocus();
  return (
    <ReviewSection title={title} headingRef={ref} description={description}>
      <ChipListEditor items={items} onChange={focusOnShrink(items, onChange, focus)} idPrefix={idPrefix} label={title} />
    </ReviewSection>
  );
}
