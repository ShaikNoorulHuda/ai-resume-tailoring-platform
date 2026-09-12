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

function ChartCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-xl bg-card p-4 ring-1 ring-foreground/10">
      <h3 className="mb-3 text-sm font-medium text-muted-foreground">{title}</h3>
      <ResponsiveContainer width="100%" height={220}>
        {children as ReactElement}
      </ResponsiveContainer>
    </div>
  );
}

function TrendChart({ data, color }: { data: TimeSeriesPoint[]; color: string }) {
  return (
    <LineChart data={data}>
      <CartesianGrid stroke={GRID_STROKE} strokeDasharray="3 3" vertical={false} />
      <XAxis dataKey="date" tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} />
      <YAxis tick={{ fill: AXIS_FILL, fontSize: 11 }} tickLine={false} axisLine={false} width={32} allowDecimals={false} />
      <Tooltip />
      <Line type="monotone" dataKey="value" stroke={color} strokeWidth={2} dot={false} />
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
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <ChartCard title="Users over time">
        <TrendChart data={data.users_over_time} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Resume generations">
        <TrendChart data={data.resume_generations} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Job searches">
        <TrendChart data={data.job_searches} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Jobs discovered">
        <TrendChart data={data.jobs_discovered} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="AI usage">
        <TrendChart data={data.ai_usage} color={CHART_BLUE} />
      </ChartCard>
      <ChartCard title="Error rate">
        <TrendChart data={data.error_rates} color={CHART_CRITICAL} />
      </ChartCard>
      <ChartCard title="Most searched roles">
        <RankingChart data={data.most_searched_roles} />
      </ChartCard>
      <ChartCard title="Most searched locations">
        <RankingChart data={data.most_searched_locations} />
      </ChartCard>
      <ChartCard title="Job sources">
        <RankingChart data={data.job_sources} />
      </ChartCard>
    </div>
  );
}
