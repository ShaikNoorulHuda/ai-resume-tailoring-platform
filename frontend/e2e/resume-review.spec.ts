import path from "node:path";

import { expect, test } from "@playwright/test";

const JD_TITLE = "E2E Review Python Engineer";

// Tailor a version, then review it: edit, get an unbacked-keyword warning,
// save, reset to the generated text, and download the PDF. Backed by the
// fake providers (JD analysis = Python/SQL/FastAPI).
test("review a tailored version: edit, warn, save, reset, download", async ({ page }) => {
  // All specs share one E2E user (auth.setup.ts); an earlier spec may have
  // uploaded resume.txt (which HAS SQL). Replace it with the no-SQL resume.
  await page.goto("/resume");
  if (await page.getByRole("button", { name: "Delete resume" }).isVisible()) {
    await page.getByRole("button", { name: "Delete resume" }).click();
    await page.getByRole("button", { name: "Yes, delete my resume" }).click();
    await expect(page.getByText("Drag and drop your resume here")).toBeVisible({ timeout: 15_000 });
  }
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures", "resume-no-sql.txt"));
  await expect(page.getByText("Drag and drop your resume here")).toBeHidden({ timeout: 15_000 });

  await page.goto("/job-descriptions");
  await page.locator("#jd-title").fill(JD_TITLE);
  await page.locator("#jd-text").fill("Senior Python Engineer. Must have Python and SQL. FastAPI is a plus.");
  await page.getByRole("button", { name: "Save job description" }).click();
  await page.getByRole("link", { name: JD_TITLE }).click();
  await page.getByRole("button", { name: "Tailor Resume" }).click();
  await page.getByRole("link", { name: /Review & edit v1 before downloading/ }).click();
  await expect(page).toHaveURL(/\/resume-versions\/.+/);

  const frame = page.locator('iframe[title="Resume PDF preview"]');
  const srcBefore = await frame.getAttribute("src");

  // delete the only bullet, add a fresh one that names an unbacked keyword
  await page.getByRole("button", { name: "Delete bullet 1" }).first().click();
  await page.getByRole("button", { name: "Add bullet" }).first().click();
  const firstBullet = page.getByRole("textbox", { name: /bullet 1$/ }).first();
  await firstBullet.fill("Built REST APIs in Python backed by SQL databases.");
  await expect(page.getByLabel("Unsaved changes")).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();

  await expect(page.getByText(/"SQL" in Work experience 1, bullet 1/)).toBeVisible({ timeout: 15_000 });
  await expect.poll(async () => frame.getAttribute("src")).not.toBe(srcBefore);
  await expect(page.getByRole("button", { name: /Reset to generated/ })).toBeVisible();

  // the deleted bullet is offered back
  await expect(page.getByText("Removed by you").first()).toBeVisible();

  await page.getByRole("button", { name: /Reset to generated/ }).click();
  await page.getByRole("button", { name: "Yes, reset" }).click();
  await expect(page.getByRole("button", { name: /Reset to generated/ })).toBeHidden({ timeout: 15_000 });

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: /Download PDF/ }).first().click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);

  // resume-tailor.spec.ts expects a fresh account with no resume (it needs
  // the upload input), so leave the shared user clean.
  await page.goto("/resume");
  await page.getByRole("button", { name: "Delete resume" }).click();
  await page.getByRole("button", { name: "Yes, delete my resume" }).click();
  await expect(page.getByText("Drag and drop your resume here")).toBeVisible({ timeout: 15_000 });
});
