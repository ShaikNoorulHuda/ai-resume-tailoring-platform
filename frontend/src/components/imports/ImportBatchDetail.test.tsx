import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ImportBatch, JobSummary } from "@/lib/types";

import { ImportBatchDetail } from "./ImportBatchDetail";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@/components/jobs/JobCard", () => ({ JobCard: ({ job }: { job: JobSummary }) => <div>{job.title}</div> }));

afterEach(cleanup);

const batch = { id: "b1", original_filename: "jobs.csv", status: "done" } as ImportBatch;
const jobs = ["Data Scientist", "ML Engineer", "Analyst"].map((title, i) => ({ id: `j${i}`, title }) as JobSummary);

describe("ImportBatchDetail", () => {
  it("selects and clears every job at once", () => {
    render(<ImportBatchDetail batch={batch} initialJobs={jobs} />);
    const all = screen.getByRole("checkbox", { name: "Select all 3 jobs" }) as HTMLInputElement;

    fireEvent.click(all);
    expect(screen.getByText("3 selected")).toBeTruthy();
    expect(all.checked).toBe(true);

    fireEvent.click(screen.getByRole("checkbox", { name: "Select ML Engineer for bulk tailoring" }));
    expect(all.checked).toBe(false);
    expect(all.indeterminate).toBe(true);

    fireEvent.click(all);
    expect(screen.getByText("3 selected")).toBeTruthy();
    fireEvent.click(all);
    expect(screen.queryByText(/selected$/)).toBeNull();
  });
});
