import { AdminNav } from "@/components/admin/AdminNav";
import { AnalyticsCharts } from "@/components/admin/AnalyticsCharts";
import { OverviewWindowSelector } from "@/components/admin/OverviewWindowSelector";
import { serverGet } from "@/lib/api";
import type { AnalyticsData } from "@/lib/types";

function parseWindow(value: string | string[] | undefined): 7 | 30 | 90 {
  const n = Number(Array.isArray(value) ? value[0] : value);
  return n === 7 || n === 90 ? n : 30;
}

export default async function AdminAnalyticsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const window = parseWindow(sp.window);
  const { body } = await serverGet<AnalyticsData>(`/api/admin/analytics?window=${window}`);

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Analytics</h1>
      <p className="mb-8 text-sm text-muted-foreground">Trends and breakdowns across the selected window.</p>
      <AdminNav />
      <div className="mb-6">
        <OverviewWindowSelector window={window} basePath="/admin/analytics" />
      </div>
      {body.data ? (
        <AnalyticsCharts key={window} data={body.data} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load analytics.</p>
      )}
    </main>
  );
}
