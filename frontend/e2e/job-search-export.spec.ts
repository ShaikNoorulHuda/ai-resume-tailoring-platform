import { test, expect } from "@playwright/test";

// Search -> save -> export, backed by FakeJobProvider's 2 canned jobs
// (backend/app/core/fake_providers.py) -- see playwright.config.ts's
// E2E_FAKE_PROVIDERS wiring. Exact spreadsheet CONTENT is already covered
// by the backend's own test_job_export.py unit tests; this only proves
// the plumbing (search renders results, save/export actually reach the
// backend and produce a real download) end-to-end through the real UI.
test("search jobs, save one, and export to Excel", async ({ page }) => {
  await page.goto("/jobs");

  await page.locator("#jf-keywords").fill("Python");
  await page.getByRole("button", { name: "Search" }).click();

  // shadcn's Card renders `data-slot="card"` on its root -- a stable
  // ancestor to scope both the title assertion and the Save button below
  // to THIS job's card, not the second job's.
  const firstCard = page.locator('[data-slot="card"]', { has: page.getByText("Senior Python Engineer") });
  await expect(page.getByText("Senior Python Engineer")).toBeVisible();
  await expect(page.getByText("Data Scientist")).toBeVisible();

  // Save the first job -- SaveHideButtons toggles its own label between
  // "Save" and "Saved" (JobCard wraps one per job, so scope to the first
  // job's card to avoid ambiguity with the second job's own Save button).
  await firstCard.getByRole("button", { name: "Save", exact: true }).click();
  await expect(firstCard.getByRole("button", { name: "Saved" })).toBeVisible();

  // ExportButton (backend/app/api/jobs.py's /export) builds a Blob client-
  // side and clicks a synthetic <a download> -- Playwright's download
  // event captures that without a real save-dialog.
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export to Excel" }).click();
  const download = await downloadPromise;

  expect(download.suggestedFilename()).toMatch(/\.xlsx$/);
  const path = await download.path();
  expect(path).toBeTruthy();
});
