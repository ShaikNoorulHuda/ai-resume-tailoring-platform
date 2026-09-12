import { AdminNav } from "@/components/admin/AdminNav";
import { OverviewMetrics } from "@/components/admin/OverviewMetrics";
import { OverviewWindowSelector } from "@/components/admin/OverviewWindowSelector";
import { serverGet } from "@/lib/api";
import type { OverviewMetrics as OverviewMetricsData } from "@/lib/types";

function parseWindow(value: string | string[] | undefined): 7 | 30 | 90 {
  const n = Number(Array.isArray(value) ? value[0] : value);
  return n === 7 || n === 90 ? n : 30;
}

export default async function AdminOverviewPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const window = parseWindow(sp.window);
  const { body } = await serverGet<OverviewMetricsData>(`/api/admin/overview?window=${window}`);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Overview</h1>
      <p className="mb-8 text-sm text-muted-foreground">System-wide activity and provider health at a glance.</p>
      <AdminNav />
      <div className="mb-6">
        <OverviewWindowSelector window={window} basePath="/admin/overview" />
      </div>
      {body.data ? (
        <OverviewMetrics key={window} data={body.data} />
      ) : (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load overview metrics.</p>
      )}
    </main>
  );
}
