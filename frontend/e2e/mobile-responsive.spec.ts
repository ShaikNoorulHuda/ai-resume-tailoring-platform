import { test, expect, type Page } from "@playwright/test";

// P1 mobile-responsiveness fix, verified against the real running app
// (real Next.js build + real FastAPI, FakeJobProvider-backed per
// playwright.config.ts) at every viewport the remediation brief names.
//
// Every page below shares one (app) layout (src/app/(app)/layout.tsx), so
// this sweep exercises the actual fixed-256px-sidebar shell the original
// audit flagged on every route that used it, not just one. Each page is
// loaded ONCE and then *resized* through every viewport (page.setViewportSize
// triggers a pure CSS reflow, no new request) rather than reloaded once per
// viewport — besides being the right tool for a pure-layout check, /jobs
// specifically must stay cheap on real requests: GET /api/jobs/search is
// rate-limited (10/minute, app/api/jobs.py), a real control this suite
// must respect rather than fight, and /jobs is exercised again (with real
// searches) in the combined nav+filters test below and in job-filters.spec.ts.
const VIEWPORTS = [
  { width: 390, height: 844 },
  { width: 375, height: 812 },
  { width: 768, height: 1024 },
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
];

// /jobs is deliberately excluded here -- see the combined nav+filters test
// below, which checks it at both a mobile and a desktop viewport using the
// two real searches it already makes.
const NON_SEARCH_PAGES = ["/dashboard", "/resume", "/profile", "/jobs/saved", "/tailor", "/settings"];

async function hasHorizontalScroll(page: Page): Promise<boolean> {
  return page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
}

for (const path of NON_SEARCH_PAGES) {
  test(`${path} has no horizontal scrollbar at any required viewport`, async ({ page }) => {
    await page.goto(path);
    for (const vp of VIEWPORTS) {
      await page.setViewportSize(vp);
      expect(await hasHorizontalScroll(page), `${path} at ${vp.width}x${vp.height}`).toBe(false);
    }
  });
}

test("mobile drawer navigation, /jobs at mobile + desktop, and the desktop sidebar — one continuous session", async ({
  page,
}) => {
  // --- Mobile (390x844): fixed sidebar replaced by a hamburger + drawer ---
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/dashboard");
  expect(await hasHorizontalScroll(page)).toBe(false);

  // The desktop <aside> is `hidden md:flex` (real display:none below md),
  // so it's absent from the accessibility tree Playwright's role queries read.
  await expect(page.getByRole("link", { name: "Find Jobs" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open navigation menu" })).toBeVisible();

  await page.getByRole("button", { name: "Open navigation menu" }).click();
  const drawerLink = page.getByRole("link", { name: "Find Jobs" });
  await expect(drawerLink).toBeVisible();
  await drawerLink.click(); // real navigation -> /jobs (1st of 2 job-search calls this test makes)

  await expect(page).toHaveURL(/\/jobs$/);
  expect(await hasHorizontalScroll(page)).toBe(false);

  // Filters live behind a "Filters" drawer button on mobile, not inline.
  await expect(page.locator("#jf-keywords")).toHaveCount(0);
  await page.getByRole("button", { name: "Filters" }).click();
  const keywordsInput = page.locator("#jf-keywords");
  await expect(keywordsInput).toBeVisible();
  await keywordsInput.fill("Engineer");
  await page.getByRole("button", { name: "Search", exact: true }).click(); // 2nd job-search call
  await expect(page).toHaveURL(/keywords=Engineer/);

  // --- Desktop (1280x800): same page, no new navigation -- proves the
  // shell reacts to viewport, it isn't two different pages that happen to
  // both work ---
  await page.setViewportSize({ width: 1280, height: 800 });
  expect(await hasHorizontalScroll(page)).toBe(false);
  await expect(page.getByRole("button", { name: "Open navigation menu" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Find Jobs" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Filters" })).toHaveCount(0);
  await expect(page.locator("#jf-keywords")).toBeVisible();
});
