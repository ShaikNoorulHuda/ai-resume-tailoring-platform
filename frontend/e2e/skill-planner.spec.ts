import path from "node:path";

import { expect, test } from "@playwright/test";

const JD_TITLE = "E2E Skill Planner Backend Engineer";

// Log in (shared storageState), make sure the no-SQL resume and one analysed
// job description exist, open Skill Planner, select SQL and see the band
// moves. Backed by the fake providers: every JD analysis asks for Python
// and SQL (backend/app/core/fake_providers.py) and resume-no-sql.txt lists
// Python and FastAPI but never SQL, so SQL is a missing skill the planner
// must rank -- with this JD among the jobs it would move.
test("open Skill Planner, select a skill and see its band moves", async ({ page }) => {
  // All specs share one E2E user; an earlier spec may have uploaded
  // resume.txt (which HAS SQL). Replace it with the no-SQL resume.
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
  await page.locator("#jd-text").fill("Backend Engineer. Must have Python and SQL. FastAPI is a plus.");
  await page.getByRole("button", { name: "Save job description" }).click();
  await page.getByRole("link", { name: JD_TITLE }).click();
  await page.getByRole("button", { name: "Analyze Match" }).click();
  await expect(page.getByText(/% Match/)).toBeVisible({ timeout: 15_000 });

  await page.getByRole("link", { name: "Skill Planner" }).click();
  await expect(page).toHaveURL(/\/skill-planner$/);
  await expect(page.getByText("If you learned one more skill, which jobs would move?")).toBeVisible();

  await page.getByRole("option", { name: /^SQL\b/ }).click();
  const table = page.getByRole("table", { name: "Band moves if you learned SQL" });
  await expect(table).toBeVisible();
  await expect(table.getByRole("link", { name: JD_TITLE })).toBeVisible();
  await expect(page.getByRole("link", { name: "I already have this" })).toHaveAttribute("href", "/resume#skill-evidence");
});
