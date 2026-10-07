import { AdminNav } from "@/components/admin/AdminNav";
import { ProviderCard } from "@/components/admin/ProviderCard";
import { serverGet } from "@/lib/api";
import type { ProviderRow } from "@/lib/types";

const SECTIONS: { kind: ProviderRow["kind"]; title: string }[] = [
  { kind: "job", title: "Job search" },
  { kind: "llm", title: "AI" },
];

export default async function AdminProvidersPage() {
  const { body } = await serverGet<ProviderRow[]>("/api/admin/providers");
  const providers = body.data ?? [];

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Providers</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Enable, disable, and configure the job search and AI providers. The backend .env picks which one is in
        use; disabling that one turns the feature off.
      </p>
      <AdminNav />
      {SECTIONS.map(({ kind, title }) => {
        // In-use provider first; the rest keep the backend's order.
        const rows = providers
          .filter((p) => p.kind === kind)
          .sort((a, b) => Number(b.active) - Number(a.active));
        if (rows.length === 0) return null;
        return (
          <section key={kind} className="mb-8">
            <h2 className="mb-3 text-sm font-medium text-muted-foreground">{title}</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              {rows.map((p) => (
                <ProviderCard key={p.id} initial={p} />
              ))}
            </div>
          </section>
        );
      })}
    </main>
  );
}
