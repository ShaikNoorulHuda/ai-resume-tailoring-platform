import type { DemoStatus } from "@/lib/types";

/**
 * Subtle top-of-page strip, only rendered when settings.DEMO_MODE is true
 * (see AppLayout, which fetches /api/demo-status server-side and passes
 * the result here) -- never rendered at all against a real deployment, so
 * it can't be mistaken for a real provider status. Shows which provider
 * is active per category, never a credential or key.
 */
export function DemoModeBanner({ status }: { status: DemoStatus }) {
  if (!status.demo_mode) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-amber-500/30 bg-amber-500/10 px-4 py-1.5 text-xs text-amber-700 dark:text-amber-400">
      <span className="font-semibold tracking-wide">DEMO MODE</span>
      <span aria-hidden className="text-amber-500/50">
        ·
      </span>
      <span>
        AI: {status.ai_provider === "demo" ? "Local Demo" : status.ai_provider === "ollama" ? "Ollama (local)" : "Anthropic"}
      </span>
      <span aria-hidden className="text-amber-500/50">
        ·
      </span>
      <span>Jobs: {status.job_provider === "demo" ? "Local Demo" : "Adzuna"}</span>
    </div>
  );
}
