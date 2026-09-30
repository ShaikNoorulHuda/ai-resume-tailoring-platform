"use client";

import { AlertTriangle } from "lucide-react";

import type { EditWarning } from "@/lib/types";
import { fieldDomId } from "@/lib/versionProfile";

export function warningLabel(where: string): string {
  const n = (s: string) => Number(s) + 1;
  let m = where.match(/^experience\[(\d+)\]\.bullets\[(\d+)\]$/);
  if (m) return `Work experience ${n(m[1])}, bullet ${n(m[2])}`;
  m = where.match(/^experience\[(\d+)\]\.title$/);
  if (m) return `Work experience ${n(m[1])} title`;
  m = where.match(/^projects\[(\d+)\]\.bullets\[(\d+)\]$/);
  if (m) return `Project ${n(m[1])}, bullet ${n(m[2])}`;
  m = where.match(/^projects\[(\d+)\]\.title$/);
  if (m) return `Project ${n(m[1])} title`;
  m = where.match(/^skills\.(\w+)\[\d+\]$/);
  if (m) return `Skills (${m[1].replace("_", " ")})`;
  if (where.startsWith("key_skills")) return "Key skills";
  m = where.match(/^certifications\[(\d+)\]$/);
  if (m) return `Certification ${n(m[1])}`;
  m = where.match(/^achievements\[(\d+)\]$/);
  if (m) return `Achievement ${n(m[1])}`;
  return "Summary";
}

export function WarningsList({ warnings }: { warnings: EditWarning[] }) {
  if (!warnings.length) return null;
  return (
    <section aria-label="Check before you send" className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-4">
      <p className="mb-2 flex items-center gap-2 text-sm font-medium text-amber-700 dark:text-amber-300">
        <AlertTriangle className="h-4 w-4" aria-hidden="true" /> Check before you send
      </p>
      <ul className="flex flex-col gap-1">
        {warnings.map((w) => (
          <li key={`${w.where}-${w.term}`}>
            <button
              type="button"
              className="text-left text-sm text-amber-800 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-primary dark:text-amber-200"
              onClick={() => {
                const el = document.getElementById(fieldDomId(w.where));
                el?.scrollIntoView({ behavior: "smooth", block: "center" });
                el?.focus();
              }}
            >
              {`"${w.term}" in ${warningLabel(w.where)} isn't in your base resume — make sure you can back it up.`}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
