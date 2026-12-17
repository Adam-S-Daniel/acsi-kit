const { test, expect } = require('@playwright/test');

test('header renders as the baseline', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('.site-header')).toHaveScreenshot('header.png');
});
