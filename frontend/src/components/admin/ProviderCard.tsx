"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { formatDateTime } from "@/lib/formatDate";
import { providerEnvSetting, providerName } from "@/lib/providerNames";
import type { ProviderConfig, ProviderRow, ProviderTestResult } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * One card per provider row. Mirrors AdminUsersTable's mutation pattern:
 * local state for the row, pending/error state per action, try/catch around
 * fetch, and the real `{data, error: {message}}` envelope parsed on failure.
 * On failure the row's prior values are left in place and the error is
 * surfaced in a banner — never a silent revert (Spec 2's review flagged that
 * exact defect once already).
 */
export function ProviderCard({ initial }: { initial: ProviderRow }) {
  const [provider, setProvider] = useState(initial);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [testing, setTesting] = useState(false);

  async function patch(body: Record<string, unknown>) {
    setPending(true);
    setError(null);
    try {
      const res = await fetch(`/api/admin/providers/${provider.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-Requested-With": "career-intel-frontend" },
        body: JSON.stringify(body),
      });
      const json = await res.json();
      if (!res.ok) {
        setError(json?.error?.message ?? "Update failed");
        return;
      }
      setProvider(json.data);
    } catch {
      setError("Network error — update may not have been saved");
    } finally {
      setPending(false);
    }
  }

  async function runTest() {
    setTesting(true);
    setTestResult(null);
    setError(null);
    try {
      const res = await fetch(`/api/admin/providers/${provider.id}/test`, {
        method: "POST",
        headers: { "X-Requested-With": "career-intel-frontend" },
      });
      const json = await res.json();
      if (!res.ok) {
        setError(json?.error?.message ?? "Test failed");
        return;
      }
      setTestResult(json.data);
    } catch {
      setError("Network error — couldn't run test");
    } finally {
      setTesting(false);
    }
  }

  const envSetting = providerEnvSetting(provider.id);

  return (
    <div
      className={cn(
        "rounded-lg border p-5",
        provider.active ? "border-primary/40" : "border-dashed border-border/60"
      )}
    >
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className={cn("font-medium", !provider.active && "text-muted-foreground")}>
              {providerName(provider.id)}
            </h3>
            {provider.active && (
              <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                In use
              </span>
            )}
          </div>
          <span
            className={cn(
              "text-xs",
              provider.connected ? "text-emerald-600" : "text-muted-foreground"
            )}
          >
            {provider.connected ? "Connected" : "Not configured"}
          </span>
        </div>
        <Button
          size="sm"
          variant={provider.enabled ? "outline" : "default"}
          disabled={pending}
          onClick={() => patch({ enabled: !provider.enabled })}
        >
          {provider.enabled ? "Disable" : "Enable"}
        </Button>
      </div>
      {!provider.active && envSetting && (
        <p className="mt-2 text-xs text-muted-foreground">
          Not in use. To switch, set <code className="font-mono" translate="no">{envSetting}</code> in the backend .env and
          restart it.
        </p>
      )}
      {provider.active && !provider.enabled && (
        <p className="mt-2 text-sm text-destructive">
          Disabled while in use: {provider.kind === "llm" ? "AI features" : "job search"} will return an error
          until you enable it.
        </p>
      )}
      {error && (
        <p className="mt-2 text-sm text-destructive" aria-live="polite">
          {error}
        </p>
      )}
      <dl className="mt-4 grid grid-cols-2 gap-2 text-sm text-muted-foreground">
        <div>Requests (24h): {provider.request_count_24h}</div>
        <div>Errors (24h): {provider.error_count_24h}</div>
        <div>Last success: {provider.last_success_at ? formatDateTime(provider.last_success_at) : "Never"}</div>
        <div>Last error: {provider.last_error ?? "None"}</div>
      </dl>
      {provider.kind === "llm" && provider.config && (
        <ProviderConfigForm config={provider.config} pending={pending} onSave={(fields) => patch(fields)} />
      )}
      <div className="mt-4 flex items-center gap-2">
        <Button size="sm" variant="outline" disabled={testing} onClick={runTest}>
          {testing ? "Testing…" : "Test"}
        </Button>
        {/* Always mounted so screen readers announce the result when it appears. */}
        <span aria-live="polite" className="min-w-0 break-words">
          {testResult && (
            <span className={testResult.success ? "text-emerald-600" : "text-destructive"}>
              {testResult.success ? `OK (${testResult.latency_ms}ms)` : testResult.error}
            </span>
          )}
        </span>
      </div>
    </div>
  );
}

type ProviderConfigFormState = {
  model: string;
  temperature: string;
  max_tokens_cap: string;
  retry_count: string;
  timeout_seconds: string;
};

const NUMERIC_FIELDS = ["temperature", "max_tokens_cap", "retry_count", "timeout_seconds"] as const;

function toFormState(config: ProviderConfig): ProviderConfigFormState {
  return {
    model: config.model,
    temperature: config.temperature?.toString() ?? "",
    max_tokens_cap: config.max_tokens_cap?.toString() ?? "",
    retry_count: config.retry_count?.toString() ?? "",
    timeout_seconds: config.timeout_seconds?.toString() ?? "",
  };
}

/**
 * Small settings form for an "llm" provider's config. Not exported — only
 * used by ProviderCard. Local form state is seeded from `config` and
 * re-synced whenever `config` changes (e.g. after a successful save updates
 * the parent's provider state). `config` itself is the diff baseline: Save
 * sends only the fields whose current form value differs from `config`, so
 * an unrelated Enable/Disable click never re-sends untouched config fields.
 */
function ProviderConfigForm({
  config,
  pending,
  onSave,
}: {
  config: ProviderConfig;
  pending: boolean;
  onSave: (fields: Record<string, unknown>) => void;
}) {
  const [form, setForm] = useState<ProviderConfigFormState>(() => toFormState(config));
  // React's documented "adjusting state when a prop changes" pattern
  // (https://react.dev/learn/you-might-not-need-an-effect#adjusting-some-state-when-a-prop-changes)
  // in place of a useEffect: setState called conditionally during render,
  // gated on the prop reference actually changing, bails out in the same
  // render pass instead of a separate post-commit effect pass -- same
  // "re-sync the draft after a successful save updates config" behavior
  // as before, without the cascading-render smell a useEffect-based reset
  // has.
  const [prevConfig, setPrevConfig] = useState(config);
  if (config !== prevConfig) {
    setPrevConfig(config);
    setForm(toFormState(config));
  }

  function handleSave() {
    const changed: Record<string, unknown> = {};
    if (form.model !== config.model) {
      changed.model = form.model;
    }
    for (const field of NUMERIC_FIELDS) {
      const raw = form[field];
      const parsed = raw === "" ? null : Number(raw);
      if (parsed !== null && Number.isNaN(parsed)) {
        continue;
      }
      if (parsed !== config[field]) {
        changed[field] = parsed;
      }
    }
    if (Object.keys(changed).length > 0) {
      onSave(changed);
    }
  }

  return (
    <div className="mt-4 grid grid-cols-2 gap-3 border-t border-border/60 pt-4 text-sm sm:grid-cols-3">
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Model</span>
        <input
          type="text"
          value={form.model}
          disabled={pending}
          onChange={(e) => setForm({ ...form, model: e.target.value })}
          className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Temperature</span>
        <input
          type="number"
          step="0.1"
          value={form.temperature}
          disabled={pending}
          onChange={(e) => setForm({ ...form, temperature: e.target.value })}
          className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Max tokens cap</span>
        <input
          type="number"
          value={form.max_tokens_cap}
          disabled={pending}
          onChange={(e) => setForm({ ...form, max_tokens_cap: e.target.value })}
          className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Retry count</span>
        <input
          type="number"
          value={form.retry_count}
          disabled={pending}
          onChange={(e) => setForm({ ...form, retry_count: e.target.value })}
          className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="text-xs text-muted-foreground">Timeout (seconds)</span>
        <input
          type="number"
          value={form.timeout_seconds}
          disabled={pending}
          onChange={(e) => setForm({ ...form, timeout_seconds: e.target.value })}
          className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm"
        />
      </label>
      <div className="flex items-end">
        <Button size="sm" disabled={pending} onClick={handleSave}>
          Save
        </Button>
      </div>
    </div>
  );
}
