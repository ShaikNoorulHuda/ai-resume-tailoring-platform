export type AuditLogFilterState = {
  actor: string;
  action: string;
  from_: string;
  to: string;
  page: string;
};

export const DEFAULT_AUDIT_LOG_FILTERS: AuditLogFilterState = {
  actor: "",
  action: "",
  from_: "",
  to: "",
  page: "",
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

/**
 * Parses a Next.js server-component `searchParams` object back into filter
 * form state. Used both to hydrate <AdminAuditLogFilters> on load and to
 * build the backend query string for the initial server-rendered fetch.
 */
export function parseAuditLogFilters(
  searchParams: Record<string, string | string[] | undefined>
): AuditLogFilterState {
  return {
    actor: firstValue(searchParams.actor),
    action: firstValue(searchParams.action),
    from_: firstValue(searchParams.from_),
    to: firstValue(searchParams.to),
    page: firstValue(searchParams.page),
  };
}

/**
 * Builds a backend-ready query string (no leading "?") from filter state,
 * omitting any field left empty. Note the wire name is `from_` (not
 * `from`) — the backend's audit-log route aliases its `from` query param
 * as `from_`, so this must be sent as-is or date filtering silently no-ops.
 */
export function auditLogFiltersToQueryString(filters: AuditLogFilterState): string {
  const params = new URLSearchParams();
  if (filters.actor) params.set("actor", filters.actor);
  if (filters.action) params.set("action", filters.action);
  if (filters.from_) params.set("from_", filters.from_);
  if (filters.to) params.set("to", filters.to);
  if (filters.page) params.set("page", filters.page);
  return params.toString();
}
