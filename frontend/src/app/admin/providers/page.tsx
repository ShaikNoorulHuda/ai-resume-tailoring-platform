import { AdminNav } from "@/components/admin/AdminNav";
import { ProviderCard } from "@/components/admin/ProviderCard";
import { serverGet } from "@/lib/api";
import type { ProviderRow } from "@/lib/types";

export default async function AdminProvidersPage() {
  const { body } = await serverGet<ProviderRow[]>("/api/admin/providers");
  const providers = body.data ?? [];

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-2 text-2xl font-semibold">Admin — Providers</h1>
      <p className="mb-8 text-sm text-muted-foreground">
        Enable, disable, and configure the job search and AI providers.
      </p>
      <AdminNav />
      <div className="grid gap-4 sm:grid-cols-2">
        {providers.map((p) => (
          <ProviderCard key={p.id} initial={p} />
        ))}
      </div>
    </main>
  );
}
