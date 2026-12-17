import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { PAGES, signIn, WIDTHS } from './pages';

/*
 * Prompt 4 and Prompt 6: every main page of every role at 320, 390, 768, 1280 and 1920 px, in light and
 * dark mode: nothing wider than the viewport, one h1, and axe clean. Runs once (desktop project; it sets
 * its own sizes). Text straight on a background photo cannot be measured by axe (it reports it as
 * "needs review"); docs/DESIGN.md explains how that contrast is guaranteed (scrim and light text).
 */
async function check(page: Page, path: string, width: number, scheme: 'light' | 'dark') {
  await page.emulateMedia({ colorScheme: scheme });
  await page.setViewportSize({ width, height: 900 });
  await page.goto(path);
  await expect(page.locator('html')).toHaveClass(scheme === 'dark' ? /\bdark\b/ : /^(?!.*\bdark\b)/);
  await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
  await expect(page.locator('h1')).toHaveCount(1);
  const wide = await page.evaluate(() => {
    const limit = document.documentElement.clientWidth;
    const out: string[] = [];
    for (const el of Array.from(document.body.querySelectorAll<HTMLElement>('*'))) {
      // Elements inside a scrolling region (wide tables, chips) may be wider: that region scrolls, not the page.
      if (el.closest('[role="region"], .overflow-x-auto, .overflow-auto, [data-scroll]')) continue;
      const r = el.getBoundingClientRect();
      if (!r.width || r.right <= limit + 1) continue;
      // UI Part 2: decorative layers cut off by a parent that hides overflow and itself fits the screen (the
      // hero's clouds and climber, the scrolling marquees) are not visible past the edge. The scrollWidth
      // check above still fails if anything really widens the page.
      let clipped = false;
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        if (/(hidden|clip)/.test(getComputedStyle(a).overflowX) && a.getBoundingClientRect().right <= limit + 1) {
          clipped = true;
          break;
        }
      }
      if (!clipped) out.push(`${el.tagName.toLowerCase()}.${el.className}`.slice(0, 120));
    }
    return { overflow: document.documentElement.scrollWidth - limit, out: out.slice(0, 5) };
  });
  expect(wide.overflow, `${path} at ${width}px (${scheme}) scrolls sideways: ${wide.out.join(' | ')}`).toBeLessThanOrEqual(0);
  expect(wide.out, `${path} at ${width}px (${scheme}) has elements wider than the screen`).toEqual([]);
  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(
    axe.violations.map((v) => `${v.id} (${v.nodes.length})`),
    `${path} at ${width}px (${scheme})`,
  ).toEqual([]);
}

for (const [who, paths] of Object.entries(PAGES)) {
  test(`design: ${who} pages fit 320 to 1920 px and are axe clean`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'Sets its own viewport sizes; runs once');
    // 10 checks per page (5 widths, light and dark); about 20 s each on a slow Windows machine.
    test.setTimeout(60_000 + paths.length * 10 * 20_000);
    if (who !== 'anonymous') await signIn(page, who);
    for (const path of paths) {
      for (const scheme of ['light', 'dark'] as const) {
        for (const width of WIDTHS) await check(page, path, width, scheme);
      }
    }
  });
}

const isTourSave = (r: { url(): string; request(): { method(): string } }) =>
  r.url().endsWith('/api/tour') && r.request().method() === 'POST';

test('tour: offered on a first sign-in, skippable, and back from the profile menu', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', 'Changes shared data; runs once');
  // Automated browsers only get the tour when they ask for it (so it never covers other tests).
  await page.addInitScript(() => window.sessionStorage.setItem('hira-tour-auto', '1'));
  await signIn(page, 'employee@demo.example');
  const restart = await page.request.get('/api/tour');
  const state = (await restart.json()) as { offer: boolean };
  const card = page.getByRole('dialog', { name: 'Welcome' });
  if (state.offer) {
    await expect(card).toBeVisible({ timeout: 10_000 });
    await card.getByRole('button', { name: 'Start the tour' }).click();
    const step = page.getByRole('dialog', { name: 'Your overview' });
    await expect(step).toBeVisible();
    await expect(page.getByTestId('tour-highlight')).toBeVisible();
    await step.getByRole('button', { name: 'Next' }).click();
    await expect(page.getByRole('dialog', { name: 'Attendance' })).toBeVisible();
    await page.getByRole('dialog', { name: 'Attendance' }).getByRole('button', { name: 'Back' }).click();
    await expect(page.getByRole('dialog', { name: 'Your overview' })).toBeVisible();
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    expect(axe.violations.map((v) => v.id)).toEqual([]);
    // Closing the card saves the skip in the background: wait for that request before asking the server.
    await Promise.all([page.waitForResponse(isTourSave), page.keyboard.press('Escape')]);
    await expect(page.getByRole('dialog', { name: 'Your overview' })).toHaveCount(0);
    expect(((await (await page.request.get('/api/tour')).json()) as { status: string }).status).toBe('skipped');
  }
  // "Take the tour again" from the profile menu.
  await page.getByRole('button', { name: /Account menu/ }).click();
  await page.getByRole('menuitem', { name: 'Take the tour again' }).click();
  await expect(page.getByRole('dialog', { name: 'Your overview' })).toBeVisible();
  await Promise.all([page.waitForResponse(isTourSave), page.getByRole('button', { name: 'Skip tour' }).click()]);
  await page.reload();
  await expect(page.getByRole('dialog', { name: 'Welcome' })).toHaveCount(0); // stored on the server
});
