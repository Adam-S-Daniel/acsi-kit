const { test, expect } = require("@playwright/test");

test("home page renders", async ({ page }) => {
  await page.goto("http://localhost:3000/");
  await expect(page.locator("body")).toContainText("Example site");
});
