import { providerName } from "@/lib/providerNames";
import type { OverviewMetrics as OverviewMetricsData } from "@/lib/types";
import { cn } from "@/lib/utils";

const METRIC_LABELS: Record<string, string> = {
  total_users: "Total users",
  active_users: "Active users",
  new_users: "New users",
  resume_uploads: "Resume uploads",
  resumes_generated: "Resumes generated",
  jobs_searched: "Jobs searched",
  jobs_returned: "Jobs returned",
  jobs_exported: "Jobs exported",
  llm_usage: "AI requests",
  api_usage: "API calls",
  errors: "Errors",
};

const METRIC_KEYS = Object.keys(METRIC_LABELS) as (keyof typeof METRIC_LABELS)[];

export function OverviewMetrics({ data }: { data: OverviewMetricsData }) {
  return (
    <div className="flex flex-col gap-8">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {METRIC_KEYS.map((key) => (
          <div key={key} className="rounded-xl bg-card p-4 ring-1 ring-foreground/10">
            <p className="text-sm text-muted-foreground">{METRIC_LABELS[key]}</p>
            <p className="mt-1 text-2xl font-semibold tabular-nums">
              {(data[key as keyof OverviewMetricsData] as number).toLocaleString()}
            </p>
          </div>
        ))}
      </div>
      <div>
        <h2 className="mb-3 text-sm font-medium text-muted-foreground">Provider health</h2>
        <div className="flex flex-col gap-2">
          {data.providers.map((p) => (
            <div key={p.id} className="flex items-center gap-3 rounded-lg border border-border/60 px-3 py-2 text-sm">
              <span
                className={cn(
                  "size-2 rounded-full",
                  p.connected && p.enabled ? "bg-emerald-500" : "bg-muted-foreground"
                )}
              />
              <span className="font-medium">{providerName(p.id)}</span>
              <span className="text-muted-foreground">
                {p.enabled ? "Enabled" : "Disabled"} · {p.connected ? "Connected" : "Not configured"}
              </span>
              <span className="ml-auto text-muted-foreground">{p.error_count_24h} errors (24h)</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
