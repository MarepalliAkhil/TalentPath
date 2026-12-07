import { expect, test } from '@playwright/test';
import { PAGES, signIn } from './pages';

/*
 * Prompt 6: review pictures of every role's main pages, phone (390 px) and desktop (1280 px), light and
 * dark, with animation on. Saved to frontend/screenshots/ (git ignores it). Not part of the normal run:
 *   set SCREENSHOTS=1 && npx playwright test e2e/screenshots.spec.ts --project=desktop
 */
const SIZES = [
  { name: 'phone', width: 390, height: 844 },
  { name: 'desktop', width: 1280, height: 860 },
];

test.use({ reducedMotion: 'no-preference' });

for (const [who, paths] of Object.entries(PAGES)) {
  test(`screenshots: ${who}`, async ({ page }, testInfo) => {
    test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
    test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
    test.setTimeout(300_000);
    if (who !== 'anonymous') await signIn(page, who);
    const folder = who === 'anonymous' ? 'public' : who.split('@')[0];
    for (const path of paths) {
      for (const scheme of ['light', 'dark'] as const) {
        for (const size of SIZES) {
          await page.emulateMedia({ colorScheme: scheme });
          await page.setViewportSize({ width: size.width, height: size.height });
          await page.goto(path);
          await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
          // Let entrance animations, count-ups and the background finish.
          await page.waitForLoadState('networkidle').catch(() => undefined);
          await page.waitForTimeout(1400);
          const name = path === '/' ? 'home' : path.replace(/^\//, '').replaceAll('/', '-');
          await page.screenshot({ path: `screenshots/${folder}/${name}-${size.name}-${scheme}.png`, fullPage: false });
        }
      }
    }
  });
}
