import path from "node:path";

import { test, expect } from "@playwright/test";

const JD_TITLE = "E2E Senior Python Engineer";

// Upload -> paste a job description -> analyze match -> tailor, backed by
// FakeLLMProvider (backend/app/core/fake_providers.py) so no real
// Anthropic call happens -- see playwright.config.ts's E2E_FAKE_PROVIDERS
// wiring. FakeLLMProvider's tailor response is an identity map (echoes
// back whatever it was given), so this proves the endpoint plumbing works
// end-to-end, not that the tailored TEXT is meaningfully different --
// that's a product concern for a real LLM, out of scope for a fake one.
test("upload a resume, analyze a job description, and tailor a version", async ({ page }) => {
  await page.goto("/resume");
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures", "resume-no-sql.txt"));
  // ResumeUpload calls router.refresh() on success, swapping ResumeUpload
  // for ResumeEditor (rendering the parsed resume) -- wait for that swap
  // rather than a fixed timeout.
  await expect(page.getByText("Drag and drop your resume here")).toBeHidden({ timeout: 15_000 });

  await page.goto("/job-descriptions");
  // An explicit title (rather than relying on JobDescriptionForm's own
  // default-from-pasted-text truncation) makes the link this test clicks
  // next deterministic.
  await page.locator("#jd-title").fill(JD_TITLE);
  await page.locator("#jd-text").fill(
    "We are hiring a Senior Python Engineer. Must have Python and SQL experience. FastAPI is a plus."
  );
  await page.getByRole("button", { name: "Save job description" }).click();

  await page.getByRole("link", { name: JD_TITLE }).click();
  await expect(page).toHaveURL(/\/job-descriptions\/.+/);

  await page.getByRole("button", { name: "Analyze Match" }).click();
  await expect(page.getByText(/% Match/)).toBeVisible({ timeout: 15_000 });

  // SQL isn't in this fixture resume, so it shows as a missing keyword.
  // "I have this" loads the resume client-side (GET /api/resume) and saves
  // the confirmation to skill evidence (PUT /api/resume).
  await page.getByRole("button", { name: /sql · I have this/i }).click();
  await expect(page.getByText(/Where did you use/)).toBeVisible();
  await expect(page.getByText("Couldn't load your resume")).toBeHidden();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText(/confirmed — re-run to count it/i)).toBeVisible();

  await page.getByRole("button", { name: "Tailor Resume" }).click();
  await expect(page.getByText(/^v1$/)).toBeVisible({ timeout: 15_000 });
});
