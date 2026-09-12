/**
 * Guard for the one destructive action a signed-in admin can take on their
 * *own* row from the /admin users table: disabling their own account.
 * Unlike Delete (which is always blocked for isSelf, see
 * AdminUsersTable.tsx) or a role change on yourself (blocked outright by
 * the backend), self-disable is intentionally still allowed -- an admin
 * may legitimately want to deactivate their own account, and the backend
 * already refuses it outright if they're the last active admin. What was
 * missing was any confirmation before it fires: clicking Disable on your
 * own row immediately revokes your own session with one click, no
 * different from clicking Enable. This flags exactly that one case so the
 * UI can interpose a confirm dialog instead of firing the PATCH straight
 * away, reusing the same Dialog pattern already used for Delete.
 */
export function requiresSelfDisableConfirmation(
  targetUserId: string,
  currentUserId: string,
  targetIsCurrentlyActive: boolean
): boolean {
  return targetUserId === currentUserId && targetIsCurrentlyActive;
}
