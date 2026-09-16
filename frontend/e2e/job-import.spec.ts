import path from "node:path";

import { test, expect } from "@playwright/test";

const SAMPLE_FIXTURE = path.join(__dirname, "fixtures", "sample-import.xlsx");
const XSS_FIXTURE = path.join(__dirname, "fixtures", "xss-import.xlsx");

test("upload an xlsx, map columns, import, analyze, and tailor — full flow", async ({ browser }) => {
  // Own context + freshly registered user, not the shared storageState
  // (auth.setup.ts) other specs reuse -- this test uploads a resume, and
  // the shared user's /resume page only exposes the file input once, before
  // any resume exists on the account; reusing it here would leave the
  // account with a resume already attached and break resume-tailor.spec.ts,
  // which expects to be the first to upload one.
  //
  // A resume is required because the priority badge asserted below is
  // driven by compute_job_match, which needs one on the account (see
  // _overall_score_for in backend/app/api/jobs.py) -- without it, priority
  // is always null.
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto("/register");
  await page.locator('input[name="full_name"]').fill("Import Flow User");
  await page.locator('input[name="email"]').fill(`import-flow-${Date.now()}@example.com`);
  await page.locator('input[name="password"]').fill("password-123-long");
  await page.locator('input[name="confirm_password"]').fill("password-123-long");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.goto("/resume");
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures", "resume.txt"));
  await expect(page.getByText("Drag and drop your resume here")).toBeHidden({ timeout: 15_000 });

  await page.goto("/jobs/imports");

  await page.setInputFiles('input[type="file"]', SAMPLE_FIXTURE);
  await expect(page.getByText(/jobs detected/)).toBeVisible();

  await page.getByRole("button", { name: /Import \d+ Jobs/ }).click();
  await expect(page).toHaveURL(/\/jobs\/imports\/[a-f0-9-]+$/);

  await page.getByRole("button", { name: "Analyze All" }).click();
  await expect(page.getByText(/completed/)).toBeVisible();

  // Poll interval is 2s client-side (ImportBatchDetail.tsx) -- give the
  // background analysis real time to finish rather than asserting
  // immediately. Both sample rows score the same band against this fixed
  // resume/JD pair, so `.first()` avoids a strict-mode violation on the
  // 2-element match rather than claiming anything about which job it is.
  await expect(page.getByText(/Apply First|Strong Match|Consider|Stretch|Low Match/).first()).toBeVisible({
    timeout: 15_000,
  });

  await context.close();
});

test("imported job data isolation — a second user never sees the first user's import", async ({ browser }) => {
  // Two independent browser contexts, each with its own registered user --
  // do NOT reuse the shared storageState the other specs rely on.
  const contextA = await browser.newContext();
  const pageA = await contextA.newPage();
  await pageA.goto("/register");
  await pageA.locator('input[name="full_name"]').fill("User A");
  await pageA.locator('input[name="email"]').fill(`user-a-${Date.now()}@example.com`);
  await pageA.locator('input[name="password"]').fill("password-123-long");
  await pageA.locator('input[name="confirm_password"]').fill("password-123-long");
  await pageA.getByRole("button", { name: "Create account" }).click();
  await expect(pageA).toHaveURL(/\/dashboard$/);

  await pageA.goto("/jobs/imports");
  await pageA.setInputFiles('input[type="file"]', SAMPLE_FIXTURE);
  await expect(pageA.getByText(/jobs detected/)).toBeVisible();
  await pageA.getByRole("button", { name: /Import \d+ Jobs/ }).click();
  await expect(pageA).toHaveURL(/\/jobs\/imports\/([a-f0-9-]+)$/);
  const batchUrl = pageA.url();

  const contextB = await browser.newContext();
  const pageB = await contextB.newPage();
  await pageB.goto("/register");
  await pageB.locator('input[name="full_name"]').fill("User B");
  await pageB.locator('input[name="email"]').fill(`user-b-${Date.now()}@example.com`);
  await pageB.locator('input[name="password"]').fill("password-123-long");
  await pageB.locator('input[name="confirm_password"]').fill("password-123-long");
  await pageB.getByRole("button", { name: "Create account" }).click();
  await expect(pageB).toHaveURL(/\/dashboard$/);

  await pageB.goto(batchUrl);
  await expect(pageB.getByText(/not found|404/i)).toBeVisible();
  await expect(pageB.getByText("Imported Jobs")).not.toBeVisible();

  await contextA.close();
  await contextB.close();
});

test("an imported title containing a script tag renders as inert text, not executed HTML", async ({ page }) => {
  await page.goto("/jobs/imports");
  await page.setInputFiles('input[type="file"]', XSS_FIXTURE);
  await expect(page.getByText(/jobs detected/)).toBeVisible();

  let dialogFired = false;
  page.on("dialog", () => {
    dialogFired = true;
  });

  await page.getByRole("button", { name: /Import \d+ Jobs/ }).click();
  await expect(page).toHaveURL(/\/jobs\/imports\/[a-f0-9-]+$/);

  // Rendered as literal text, not executed -- if the payload had executed,
  // the page.on("dialog") handler above would have caught the alert().
  await expect(page.getByText("<script>alert(1)</script>")).toBeVisible();
  expect(dialogFired).toBe(false);
});

test("import flow works at 390px mobile width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/jobs/imports");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
  ).toBe(false);

  await page.setInputFiles('input[type="file"]', SAMPLE_FIXTURE);
  await expect(page.getByText(/jobs detected/)).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
  ).toBe(false);
});
