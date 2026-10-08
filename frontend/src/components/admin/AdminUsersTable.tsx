"use client";

import { ShieldCheck, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { requiresSelfDisableConfirmation } from "@/lib/adminSelfActions";
import { formatDate } from "@/lib/formatDate";
import type { AdminUserRow } from "@/lib/types";
import { cn } from "@/lib/utils";

function RoleBadge({ role }: { role: string }) {
  const isAdmin = role === "ADMIN";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
        isAdmin ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground"
      )}
    >
      {isAdmin && <ShieldCheck className="size-3" />}
      {role}
    </span>
  );
}

/**
 * Owns the row-level admin mutations for /admin: role change and
 * enable/disable both fire immediately (reversible, no confirmation);
 * delete opens a confirm Dialog first (irreversible). All three call the
 * PATCH/DELETE proxy at /api/admin/users/[id]. Unlike SaveHideButtons this
 * is not optimistic — the row keeps its prior value until the request
 * resolves — but on failure (a non-2xx response, e.g. the backend's 409
 * "Cannot remove the last active admin", or a network error) it surfaces
 * the backend's error message in a dismissible banner above the table
 * instead of failing silently.
 *
 * One exception to "enable/disable fires immediately": disabling *your
 * own* row also opens a confirm Dialog first (reusing the same pattern as
 * delete), because unlike every other enable/disable click this one
 * revokes the acting admin's own session immediately with no way to
 * undo it from this screen afterward. See requiresSelfDisableConfirmation.
 */
export function AdminUsersTable({ initialUsers, currentUserId }: { initialUsers: AdminUserRow[]; currentUserId: string }) {
  const [users, setUsers] = useState(initialUsers);
  // Per row: two rows can have requests in flight at once, and the first to
  // finish must not unlock the other.
  const [pendingIds, setPendingIds] = useState<string[]>([]);
  const isPending = (id: string | undefined) => id !== undefined && pendingIds.includes(id);
  const [deleteTarget, setDeleteTarget] = useState<AdminUserRow | null>(null);
  const [selfDisableTarget, setSelfDisableTarget] = useState<AdminUserRow | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function patchUser(id: string, body: { is_active?: boolean; role?: string }) {
    setPendingIds((ids) => [...ids, id]);
    setError(null);
    try {
      const res = await fetch(`/api/admin/users/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const errorBody = await res.json().catch(() => null);
        setError(errorBody?.error?.message ?? "Couldn't update user");
        return;
      }
      const { data } = (await res.json()) as { data: AdminUserRow };
      setUsers((current) => current.map((u) => (u.id === id ? data : u)));
    } catch {
      setError("Couldn't update user — check your connection and try again");
    } finally {
      setPendingIds((ids) => ids.filter((x) => x !== id));
    }
  }

  async function confirmSelfDisable() {
    if (!selfDisableTarget) return;
    const id = selfDisableTarget.id;
    setSelfDisableTarget(null);
    await patchUser(id, { is_active: false });
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    setPendingIds((ids) => [...ids, id]);
    setError(null);
    try {
      const res = await fetch(`/api/admin/users/${id}`, { method: "DELETE" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        setError(body?.error?.message ?? "Couldn't delete user");
        return;
      }
      setUsers((current) => current.filter((u) => u.id !== id));
    } catch {
      setError("Couldn't delete user — check your connection and try again");
    } finally {
      setPendingIds((ids) => ids.filter((x) => x !== id));
      setDeleteTarget(null);
    }
  }

  return (
    <>
      {error && (
        <div role="alert" className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-sm text-destructive">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="shrink-0 rounded p-0.5 hover:bg-destructive/20"
            aria-label="Dismiss error"
          >
            <X className="size-4" />
          </button>
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border border-border/60 shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-muted/60 text-left">
            <tr>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Email</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Name</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Role</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Active</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Joined</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Last login</th>
              <th className="px-4 py-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Actions</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                  No users match these filters.
                </td>
              </tr>
            ) : (
              users.map((user, i) => {
                const isSelf = user.id === currentUserId;
                const pending = isPending(user.id);
                return (
                  <tr
                    key={user.id}
                    className={cn(
                      "border-t border-border/60 transition-colors hover:bg-accent/60",
                      i % 2 === 1 && "bg-muted/20"
                    )}
                  >
                    <td className="px-4 py-2.5">{user.email}</td>
                    <td className="px-4 py-2.5">{user.full_name}</td>
                    <td className="px-4 py-2.5">
                      {isSelf ? (
                        <RoleBadge role={user.role} />
                      ) : (
                        <select
                          value={user.role}
                          disabled={pending}
                          onChange={(e) => patchUser(user.id, { role: e.target.value })}
                          className="rounded-lg border border-input bg-transparent px-2 py-1 text-xs"
                        >
                          <option value="USER">USER</option>
                          <option value="ADMIN">ADMIN</option>
                        </select>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <Button
                        variant={user.is_active ? "outline" : "default"}
                        size="sm"
                        disabled={pending}
                        onClick={() => {
                          if (requiresSelfDisableConfirmation(user.id, currentUserId, user.is_active)) {
                            setSelfDisableTarget(user);
                            return;
                          }
                          patchUser(user.id, { is_active: !user.is_active });
                        }}
                      >
                        {user.is_active ? "Disable" : "Enable"}
                      </Button>
                    </td>
                    <td className="px-4 py-2.5 text-muted-foreground">{formatDate(user.created_at)}</td>
                    <td className="px-4 py-2.5 text-muted-foreground">
                      {user.last_login_at ? formatDate(user.last_login_at) : "Never"}
                    </td>
                    <td className="px-4 py-2.5">
                      {!isSelf && (
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={pending}
                          onClick={() => setDeleteTarget(user)}
                        >
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <Dialog open={selfDisableTarget !== null} onOpenChange={(open) => !open && setSelfDisableTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Disable your own account?</DialogTitle>
            <DialogDescription>
              You will be signed out immediately and lose admin access. Another admin can re-enable your
              account afterward.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setSelfDisableTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={confirmSelfDisable}
              disabled={isPending(selfDisableTarget?.id)}
            >
              Disable my account
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={deleteTarget !== null} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {deleteTarget?.email}?</DialogTitle>
            <DialogDescription>
              This permanently deletes the account and all of its data. This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={confirmDelete} disabled={isPending(deleteTarget?.id)}>
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
