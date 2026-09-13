import { test as setup, expect } from "@playwright/test";

// Registers one fresh test user against the E2E_FAKE_PROVIDERS-backed
// backend and saves the resulting (cookie-based) auth state -- every
// journey spec reuses this via playwright.config.ts's "chromium" project
// storageState instead of registering/logging in per-test.
const AUTH_FILE = "e2e/.auth/user.json";

setup("register a test user", async ({ page }) => {
  await page.goto("/register");

  // RegisterForm's shadcn FormLabel/FormControl associate label<->input via
  // a matching id/htmlFor pair that doesn't reach Playwright's ARIA
  // accessible-name computation the way getByLabel expects (confirmed via
  // a real run: getByLabel('Full Name') times out, the ARIA snapshot shows
  // the label as a plain "generic" node, not a proper label-for-textbox
  // association) -- react-hook-form's `name` attribute on each input is a
  // stable, unambiguous alternative already present in the real DOM.
  await page.locator('input[name="full_name"]').fill("E2E Test User");
  await page.locator('input[name="email"]').fill("e2e-user@example.com");
  await page.locator('input[name="password"]').fill("e2e-test-password-123");
  await page.locator('input[name="confirm_password"]').fill("e2e-test-password-123");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page).toHaveURL(/\/dashboard$/);
  await page.context().storageState({ path: AUTH_FILE });
});
