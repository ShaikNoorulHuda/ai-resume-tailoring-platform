"use client";

import type { ReactElement, ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { providerName } from "@/lib/providerNames";
import type { AnalyticsData, BreakdownPoint, TimeSeriesPoint } from "@/lib/types";

// Sequential blue for the 8 magnitude/trend charts — themed via CSS variables
// (`--chart-analytics-blue`, defined per light/dark in globals.css) since
// recharts needs a real color string but must still track the active theme.
const CHART_BLUE = "var(--chart-analytics-blue)";
// Status-red for the error-rate chart only, representing system health.
// Same value in both themes, paired with the "Error rate" text label below —
// never color alone.
const CHART_CRITICAL = "var(--chart-analytics-critical)";
const GRID_STROKE = "var(--border)";
const AXIS_FILL = "var(--muted-foreground)";

/** True when a dataset has no points, or every point's value is 0 — the
 * common "no history yet" case (e.g. right after this branch ships, before
 * any usage events carry the newly-tracked field). Both TimeSeriesPoint and
 * BreakdownPoint share a numeric `value` field, so one check covers both
 * chart kinds. */
function isEmptyDataset(data: { value: number }[], treatAllZeroAsEmpty: boolean): boolean {
  return data.length === 0 || (treatAllZeroAsEmpty && data.every((point) => point.value === 0));
}

function ChartCard({
  title,
  data,
  treatAllZeroAsEmpty = true,
  children,
}: {
  title: string;
  data: { value: number }[];
  /** All-zero means "nothing to show" for the 8 count/breakdown series, but
   * for the error-rate series all-zero is the single most valuable state
   * ("everything succeeded") — showing "No data" there would lie about a
   * healthy window being indistinguishable from an empty/broken one. The
   * error-rate card passes `false` so it only counts a truly empty series
   * (no buckets at all) as "no data", not a flat 0% line. */
  treatAllZeroAsEmpty?: boolean;
  children: ReactNode;
}) {
  const empty = isEmptyDataset(data, treatAllZeroAsEmpty);
  return (
    <div className="rounded-xl bg-card p-4 ring-1 ring-foreground/10">
      <h3 className="mb-3 text-sm font-medium text-muted-foreground">{title}</h3>
      {empty ? (
        <div className="flex h-[220px] items-center justify-center text-sm text-muted-foreground">
          No data in this window
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={220}>
          {children as ReactElement}
        </ResponsiveContainer>
      )}
    </div>
  );
}

function TrendChart({
  data,
  color,
  percent = false,
}: {
  data: TimeSeriesPoint[];
  color: string;
  /** The error-rate series is a 0.0-1.0 fraction, not a count — it needs a
   * percentage axis/tooltip and must NOT force integer-only ticks the way
   * the count charts do (allowDecimals={false} on a 0-1 series collapses
   * every realistic rate to a flat line at 0). */
  percent?: boolean;
}) {
  return (
    <LineChart data={data}>
      <CartesianGrid stroke={GRID_STROKE} strokeDasharray="3 3" vertical={false} />
      <XAxis dataKey="date" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} />
      {percent ? (
        <YAxis
          tick={{ fill: AXIS_FILL, fontSize: 11 }}
          tickLine={false}
          axisLine={false}
          width={40}
          domain={[0, "auto"]}
          tickFormatter={(value: number) => `${(value * 100).toFixed(1)}%`}
        />
      ) : (
        <YAxis
          tick={{ fill: AXIS_FILL, fontSize: 11 }}
          tickLine={false}
          axisLine={false}
          width={32}
          allowDecimals={false}
        />
      )}
      {percent ? (
        <Tooltip formatter={(value) => [`${(Number(value) * 100).toFixed(1)}%`, "Error rate"]} />
      ) : (
        <Tooltip />
      )}
      <Line
        type="monotone"
        dataKey="value"
        stroke={color}
        strokeWidth={2}
        dot={false}
        name={percent ? "Error rate" : undefined}
      />
    </LineChart>
  );
}

function RankingChart({ data }: { data: BreakdownPoint[] }) {
  return (
    <BarChart data={data} layout="vertical" margin={{ left: 24 }}>
      <CartesianGrid stroke={GRID_STROKE} strokeDasharray="3 3" horizontal={false} />
      <XAxis type="number" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} allowDecimals={false} />
      <YAxis
        type="category"
        dataKey="label"
        tick={{ fill: AXIS_FILL, fontSize: 11 }}
        tickLine={false}
        axisLine={false}
        width={110}
      />
      <Tooltip />
      <Bar dataKey="value" fill={CHART_BLUE} radius={[0, 4, 4, 0]} />
    </BarChart>
  );
}

export function AnalyticsCharts({ data }: { data: AnalyticsData }) {
  // Sources arrive as provider ids ("demo-jobs"); show their display names.
  const jobSources = data.job_sources.map((point) => ({ ...point, label: providerName(point.label) }));
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <ChartCard title="Users over time" data={data.users_over_time}>
        <TrendChart data={data.users_over_time} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Resume generations" data={data.resume_generations}>
        <TrendChart data={data.resume_generations} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Job searches" data={data.job_searches}>
        <TrendChart data={data.job_searches} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Jobs discovered" data={data.jobs_discovered}>
        <TrendChart data={data.jobs_discovered} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="AI usage" data={data.ai_usage}>
        <TrendChart data={data.ai_usage} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Error rate" data={data.error_rates} treatAllZeroAsEmpty={false}>
        <TrendChart data={data.error_rates} color={CHART_CRITICAL} percent />
      </ChartCard>
      <ChartCard title="Most searched roles" data={data.most_searched_roles}>
        <RankingChart data={data.most_searched_roles} />
      </ChartCard>
      <ChartCard title="Most searched locations" data={data.most_searched_locations}>
        <RankingChart data={data.most_searched_locations} />
      </ChartCard>
      <ChartCard title="Job sources" data={jobSources}>
        <RankingChart data={jobSources} />
      </ChartCard>
    </div>
  );
}
