export type AdminUserFilterState = {
  role: string;
  is_active: string;
};

export const DEFAULT_ADMIN_USER_FILTERS: AdminUserFilterState = {
  role: "",
  is_active: "",
};

function firstValue(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

export function parseAdminUserFilters(
  searchParams: Record<string, string | string[] | undefined>
): AdminUserFilterState {
  return {
    role: firstValue(searchParams.role),
    is_active: firstValue(searchParams.is_active),
  };
}

export function adminUserFiltersToQueryString(filters: AdminUserFilterState): string {
  const params = new URLSearchParams();
  if (filters.role) params.set("role", filters.role);
  if (filters.is_active) params.set("is_active", filters.is_active);
  return params.toString();
}
