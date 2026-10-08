import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdminUserRow } from "@/lib/types";

import { AdminUsersTable } from "./AdminUsersTable";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const row = (id: string, email: string): AdminUserRow => ({
  id, email, full_name: email, role: "USER", is_active: true, created_at: "2026-10-01T00:00:00Z", last_login_at: null,
});

const disableButtons = () => screen.getAllByRole("button", { name: "Disable" }) as HTMLButtonElement[];

describe("AdminUsersTable", () => {
  it("announces a failed update as an alert", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: { message: "Cannot remove the last active admin" } }) }));
    render(<AdminUsersTable initialUsers={[row("a", "a@x.com")]} currentUserId="me" />);
    await act(async () => {
      fireEvent.click(disableButtons()[0]);
    });
    expect(screen.getByRole("alert").textContent).toContain("Cannot remove the last active admin");
  });

  it("keeps a row locked while its own request is still in flight", async () => {
    const resolvers: Record<string, (v: unknown) => void> = {};
    vi.stubGlobal("fetch", vi.fn((url: string) => new Promise((r) => { resolvers[url] = r; })));
    render(<AdminUsersTable initialUsers={[row("a", "a@x.com"), row("b", "b@x.com")]} currentUserId="me" />);

    fireEvent.click(disableButtons()[0]);
    fireEvent.click(disableButtons()[1]);
    expect(disableButtons().map((b) => b.disabled)).toEqual([true, true]);

    await act(async () => {
      resolvers["/api/admin/users/a"]({ ok: true, json: async () => ({ data: { ...row("a", "a@x.com"), is_active: false } }) });
    });
    // a finished; b's request is still pending, so b stays locked
    expect((screen.getByRole("button", { name: "Disable" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
