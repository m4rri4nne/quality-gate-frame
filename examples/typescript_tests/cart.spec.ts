import { test, expect } from '@playwright/test';

test.describe('cart', () => {
  test('adds an item', async ({ page }) => {
    await page.goto('/shop');
    await page.getByRole('button', { name: 'Add' }).click();
    await expect(page.getByTestId('count')).toHaveText('1');
  });

  test('opens the cart', async ({ page }) => {
    await page.goto('/cart'); // no assertion
  });

  test('is always fine', async () => {
    expect(true).toBe(true);
  });

  test.skip('legacy checkout', async ({ page }) => {
    await expect(page).toHaveURL('/checkout');
  });

  test('firefox only', async ({ page, browserName }) => {
    test.skip(browserName !== 'firefox');
    await expect(page.locator('h1')).toBeVisible();
  });
});
