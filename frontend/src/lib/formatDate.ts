/**
 * `new Date(x).toLocaleDateString()`/`.toLocaleString()` with no explicit
 * locale reads the RUNTIME'S OWN default locale -- Node's on the server
 * (during SSR), the browser's on the client (during hydration). Those two
 * routinely differ (server often "en-US", browser often the visitor's own
 * locale), so the exact same date renders as different TEXT in each place
 * -- a hydration mismatch Next.js has to discard and re-render the whole
 * subtree to recover from (confirmed live: server "16/09/2026" vs client
 * "9/16/2026" for the identical timestamp).
 *
 * Pinning the locale explicitly (`en-GB` here) makes both environments
 * compute the exact same string regardless of either one's own default
 * locale -- this is Next.js's own documented fix for this exact error
 * class, not a new approach invented here.
 */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "numeric", year: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}
