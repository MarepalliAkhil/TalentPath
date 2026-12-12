import { expect, test, type Locator, type Page } from '@playwright/test';

/*
 * D-171: the phone navigation. Runs in the mobile-390 project and resizes itself to 320, 360, 390 and 430 px.
 * Public pages only, so it needs no sign-in; the signed-in bar uses the same component (Vitest covers it).
 */
const WIDTHS = [320, 360, 390, 430];

test.skip(({ isMobile }) => !isMobile, 'Phone layout only: runs in the mobile-390 project');

async function box(locator: Locator) {
  const b = await locator.boundingBox();
  if (!b) throw new Error('not visible');
  return b;
}

function intersects(a: { x: number; y: number; width: number; height: number }, b: typeof a) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

async function noHorizontalOverflow(page: Page) {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(extra).toBeLessThanOrEqual(0);
}

for (const width of WIDTHS) {
  test(`the top bar is one line of 56 to 64 px at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    for (const path of ['/', '/jobs', '/for-recruiters', '/login']) {
      await page.goto(path);
      const bar = page.getByTestId('site-bar');
      const toggle = page.getByRole('button', { name: 'Open menu' });
      await expect(toggle).toBeVisible();
      const barBox = await box(bar);
      expect(barBox.height, path).toBeGreaterThanOrEqual(56);
      expect(barBox.height, path).toBeLessThanOrEqual(64);
      // Logo and toggle sit on the same line, inside the bar.
      const logo = await box(page.getByRole('link', { name: 'TalentPath home' }));
      const t = await box(toggle);
      expect(Math.abs(logo.y + logo.height / 2 - (t.y + t.height / 2)), path).toBeLessThan(4);
      expect(t.width).toBeGreaterThanOrEqual(44);
      expect(t.height).toBeGreaterThanOrEqual(44);
      await noHorizontalOverflow(page);
    }
  });

  test(`the For recruiters section bar sits under the top bar at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/for-recruiters');
    const bar = page.getByTestId('site-bar');
    const sections = page.getByTestId('section-bar');
    await page.getByTestId('section-toggle').click();
    await page
      .getByRole('navigation', { name: 'Sections' })
      .getByRole('link', { name: /The journey/ })
      .click();
    await expect(page.getByTestId('section-toggle')).toContainText('2 of 12');
    await page.waitForTimeout(400);
    const a = await box(bar);
    const b = await box(sections);
    expect(intersects(a, b)).toBe(false);
    expect(b.y).toBeGreaterThanOrEqual(a.y + a.height);
    const heading = await box(page.getByRole('heading', { level: 2, name: 'The journey' }));
    expect(heading.y).toBeGreaterThanOrEqual(b.y + b.height);
    await noHorizontalOverflow(page);
  });
}

test('the menu opens, closes with Escape and navigates', async ({ page }) => {
  await page.goto('/for-recruiters');
  const toggle = page.getByRole('button', { name: 'Open menu' });
  await toggle.click();
  const menu = page.getByRole('dialog', { name: 'Menu' });
  await expect(menu).toBeVisible();
  await expect(page.getByRole('button', { name: 'Close menu' })).toHaveAttribute('aria-expanded', 'true');
  await expect(menu.getByRole('link', { name: 'Create account' })).toBeVisible();
  // The panel opens under the bar, never over it.
  expect(intersects(await box(page.getByTestId('site-bar')), await box(menu))).toBe(false);
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await expect(page.getByRole('button', { name: 'Open menu' })).toBeFocused();
  await page.getByRole('button', { name: 'Open menu' }).click();
  await page.getByRole('dialog', { name: 'Menu' }).getByRole('link', { name: 'Jobs' }).click();
  await expect(page).toHaveURL(/\/jobs$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Open roles' })).toBeVisible();
  await expect(page.getByRole('dialog', { name: 'Menu' })).toBeHidden();
});

test('the HIRA button never covers the end of the page', async ({ page }) => {
  await page.goto('/for-recruiters');
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForTimeout(300);
  const launcher = await box(page.getByRole('button', { name: /Ask HIRA/ }));
  const footer = page.locator('footer');
  for (const link of await footer.getByRole('link').all()) {
    expect(intersects(await box(link), launcher)).toBe(false);
  }
});
