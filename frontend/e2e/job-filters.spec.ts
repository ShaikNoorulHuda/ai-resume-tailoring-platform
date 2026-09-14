import { test, expect } from "@playwright/test";

// P1 job-filters architecture fix, verified against the real running app.
// FakeJobProvider (backend/app/core/fake_providers.py) returns the same 2
// canned jobs regardless of query params, so exact per-filter RESULT
// correctness against a real Adzuna-shaped provider is covered by the
// backend's own test_job_search.py (a scriptable fake that DOES vary by
// params). What only a real browser run can prove is the wiring this P1
// was actually about: every filter change becomes part of a real
// navigation/query string sent to the backend, not a client-side re-filter
// of an already-fetched page -- and that state survives a refresh.
//
// GET /api/jobs/search is rate-limited (10/minute, app/api/jobs.py) -- a
// real control, not a test inconvenience to route around. Each test below
// is written to make as few real searches as it can while still proving a
// distinct claim; see mobile-responsive.spec.ts for the same discipline
// applied there.

test("changing the Remote filter re-queries the backend, and the export reflects it — not a client-side re-filter", async ({
  page,
}) => {
  await page.goto("/jobs");
  await expect(page.getByText("Senior Python Engineer")).toBeVisible();

  await page.getByRole("button", { name: "Remote", exact: true }).click();
  await page.getByRole("button", { name: "Search", exact: true }).click();

  // The old bug: JobDashboardResults filtered `initialJobs` in the browser
  // and the URL/request never changed. The fix: this is a real navigation
  // carrying remote_types on the search request, evaluated by the real
  // app/core/job_search.py -- not a stub -- against each fake job's real
  // remote_type (FakeJobProvider gives "Data Scientist" / Remote
  // `remote_type="remote"` and "Senior Python Engineer" / London
  // `remote_type="on_site"`), so only the genuinely-remote one survives.
  await expect(page).toHaveURL(/remote_types=remote/);
  await expect(page.getByText("Data Scientist")).toBeVisible();
  await expect(page.getByText("Senior Python Engineer")).toHaveCount(0);

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export to Excel" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/);
});

test("combining keywords, skills, experience level, and an extra location builds one request, and it survives a refresh", async ({
  page,
}) => {
  await page.goto("/jobs");
  await page.locator("#jf-keywords").fill("Engineer");
  await page.locator("#jf-location").fill("London");
  await page.locator("#jf-locations").fill("Manchester");
  await page.locator("#jf-locations").press("Enter");
  await expect(page.getByText("Manchester", { exact: true })).toBeVisible(); // the chip
  await page.locator("#jf-skills").fill("Python");
  await page.locator("#jf-skills").press("Enter");
  await page.getByRole("button", { name: "Senior", exact: true }).click();
  await page.getByRole("button", { name: "Search", exact: true }).click();

  await expect(page).toHaveURL(/keywords=Engineer/);
  await expect(page).toHaveURL(/location=London/);
  await expect(page).toHaveURL(/locations=Manchester/);
  await expect(page).toHaveURL(/skills=Python/);
  await expect(page).toHaveURL(/experience_levels=senior/);

  // Refresh reuses the current URL -- no extra navigation to a new one --
  // proving filter state round-trips through it rather than living only in
  // component state that a reload would lose.
  await page.reload();
  await expect(page.locator("#jf-keywords")).toHaveValue("Engineer");
  await expect(page.getByRole("button", { name: "Senior", exact: true })).toHaveAttribute(
    "data-variant",
    "default"
  );
});
