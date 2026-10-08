import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BulkTailorBar } from "./BulkTailorBar";

const op = (over: Record<string, unknown>) => ({
  id: "op1", op_type: "tailor", status: "running", total: 3, processed_count: 0, failed_count: 0, failed_job_ids: [], ...over,
});
const reply = (data: unknown) => ({ ok: true, json: async () => ({ data, error: null }) });

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("BulkTailorBar", () => {
  it("shows live progress while tailoring runs, then links to the results", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply(op({})))
      .mockResolvedValueOnce(reply(op({ processed_count: 1 })))
      .mockResolvedValueOnce(reply(op({ status: "done", processed_count: 2, failed_count: 1, failed_job_ids: ["j3"] })));
    vi.stubGlobal("fetch", fetchMock);
    render(<BulkTailorBar selectedIds={["j1", "j2", "j3"]} />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Generate tailored resumes" }));
    });
    expect(screen.getByRole("status").textContent).toContain("0 of 3 done");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByRole("status").textContent).toContain("1 of 3 done");
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(screen.getByRole("status").textContent).toContain("2 resumes ready, 1 failed");
    expect(screen.getByRole("link", { name: "See tailored resumes" }).getAttribute("href")).toBe("/tailor");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1][0]).toBe("/api/bulk-operations/op1");
  });

  it("shows the server's message when tailoring can't start", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: { message: "Upload a resume first" } }) }));
    render(<BulkTailorBar selectedIds={["j1"]} />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Generate tailored resumes" }));
    });
    expect(screen.getByRole("alert").textContent).toBe("Upload a resume first");
  });
});
