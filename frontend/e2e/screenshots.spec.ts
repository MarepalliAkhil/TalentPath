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

// UI Part 2: the logo intro plays once per browser session; the pictures skip it with its session flag.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.sessionStorage.setItem('tp-intro-seen', '1'));
});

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

/*
 * Prompt 13: the climbing hero on desktop and on a phone (after the climb, about 6 s), the HIRA chat open,
 * and Apply with HIRA, light and dark.
 */
test('screenshots: hero, HIRA chat and Apply with HIRA', async ({ page }, testInfo) => {
  test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
  test.setTimeout(300_000);
  const sizes = [...SIZES, { name: 'small', width: 320, height: 640 }, { name: 'wide', width: 1920, height: 1080 }];
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const size of sizes) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto('/');
      await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(7000); // the climb takes about 6 seconds
      await page.screenshot({ path: `screenshots/hero/home-${size.name}-${scheme}.png`, fullPage: false });
      await page.screenshot({ path: `screenshots/hero/home-${size.name}-${scheme}-full.png`, fullPage: true });
    }
    await page.setViewportSize({ width: 1280, height: 860 });
    await page.goto('/');
    await page.getByRole('button', { name: 'Ask HIRA' }).click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `screenshots/hira/ask-hira-desktop-${scheme}.png` });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/jobs');
    const first = page.getByRole('article').first().getByRole('link').first();
    await first.click();
    await page
      .getByRole('link', { name: /Apply with HIRA/ })
      .first()
      .click();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `screenshots/hira/apply-with-hira-phone-${scheme}.png` });
  }
  await signIn(page, 'candidate@demo.example');
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 1280, height: 860 });
    await page.goto('/jobs');
    await page.getByRole('article').first().getByRole('link').first().click();
    await page
      .getByRole('link', { name: /Apply with HIRA/ })
      .first()
      .click();
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `screenshots/hira/apply-with-hira-candidate-${scheme}.png` });
  }
});

/*
 * UI Part 2: the signature sections. Home (ticker, featured role and skill chips, flip-book), jobs
 * (shortlist tray and comparison, Find your path, Top roles, department strips), the profile hero, the
 * recruiter's flipped pipeline card, the manager's team, the employee's payslip and the admin's health
 * tiles, light and dark, phone and desktop.
 */
test('screenshots: UI Part 2 sections', async ({ page }, testInfo) => {
  test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
  test.setTimeout(600_000);
  const shot = async (name: string, full = true) => {
    await page.waitForLoadState('networkidle').catch(() => undefined);
    await page.waitForTimeout(1500);
    await page.screenshot({ path: `screenshots/part2/${name}.png`, fullPage: full });
  };
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto('/');
      await page.waitForTimeout(6500);
      await shot(`home-${size.name}-${scheme}`);
      await page.goto('/jobs');
      await page
        .getByRole('button', { name: /^Add .* to your shortlist$/ })
        .first()
        .click();
      await page
        .getByRole('button', { name: /^Add .* to your shortlist$/ })
        .first()
        .click();
      await shot(`jobs-${size.name}-${scheme}`);
      await page.getByRole('button', { name: /^Shortlist/ }).click();
      for (const box of await page.getByRole('checkbox', { name: /^Compare / }).all()) await box.check();
      await page.getByRole('button', { name: /^Compare \(/ }).click();
      await shot(`compare-${size.name}-${scheme}`, false);
      await page.keyboard.press('Escape');
      await page.evaluate(() => window.localStorage.removeItem('tp-shortlist'));
    }
  }
  const roles: [string, string[]][] = [
    ['candidate@demo.example', ['/profile', '/candidate']],
    ['recruiter@demo.example', ['/profile']],
    ['manager@demo.example', ['/manager', '/attendance']],
    ['employee@demo.example', ['/profile', '/hr/policies', '/payroll']],
    ['hr@demo.example', ['/hr/pipeline', '/onboarding']],
    ['admin@demo.example', ['/admin']],
  ];
  for (const [email, paths] of roles) {
    await signIn(page, email);
    const who = email.split('@')[0];
    for (const scheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      for (const size of SIZES) {
        await page.setViewportSize({ width: size.width, height: size.height });
        for (const path of paths) {
          await page.goto(path);
          await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
          await shot(`${who}${path.replaceAll('/', '-')}-${size.name}-${scheme}`);
        }
        if (who === 'recruiter') {
          await page.goto('/recruiter/jobs');
          await page
            .getByRole('link', { name: /Board|Pipeline/ })
            .first()
            .click()
            .catch(() => undefined);
          const why = page.getByRole('button', { name: /^Why this score/ }).first();
          if (await why.count()) await why.click();
          await shot(`recruiter-board-${size.name}-${scheme}`, false);
        }
        if (who === 'employee') {
          const slip = page.getByRole('link', { name: /payslip/i }).first();
          if (await slip.count()) {
            await slip.click();
            await shot(`employee-payslip-${size.name}-${scheme}`);
          }
        }
      }
    }
    await page.context().clearCookies();
  }
});

/*
 * UI Part 3: the product pictures on For recruiters, written to public/for-recruiters/ (served by the site).
 * Only with RECRUITER_SHOTS=1, using the e2e database's demo data (`npm run shots:recruiters`). Until they
 * exist the page draws a placeholder window instead, never a broken image.
 */
const RECRUITER_SHOTS: { name: string; who: string | null; path: string; then?: string }[] = [
  { name: 'home', who: null, path: '/' },
  { name: 'recruiter-board', who: 'recruiter@demo.example', path: '/recruiter/jobs', then: 'Board' },
  { name: 'payroll', who: 'manager@demo.example', path: '/payroll' },
  { name: 'audit-log', who: 'admin@demo.example', path: '/admin/audit' },
];

test('for recruiters: product screenshots', async ({ page }, testInfo) => {
  test.skip(!process.env.RECRUITER_SHOTS, 'Only with RECRUITER_SHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own size; runs once');
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.emulateMedia({ colorScheme: 'light' });
  for (const item of RECRUITER_SHOTS) {
    await page.context().clearCookies();
    if (item.who) await signIn(page, item.who);
    await page.goto(item.path);
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
    if (item.then) {
      await page
        .getByRole('link', { name: new RegExp(item.then) })
        .first()
        .click()
        .catch(() => undefined);
      await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
    }
    await page.waitForLoadState('networkidle').catch(() => undefined);
    await page.waitForTimeout(item.name === 'home' ? 6500 : 1500); // the home hero finishes its climb
    await page.screenshot({ path: `public/for-recruiters/${item.name}.jpg`, type: 'jpeg', quality: 80 });
  }
});

/*
 * The story film: all eight scenes on desktop (1280 x 800) and on a phone (390 x 844), light and dark, written to
 * screenshots/story/. Each scene is opened with its step button, and the test checks the scene holds one picture only.
 * Only with SCREENSHOTS=1.
 */
test('screenshots: story scenes on desktop and phone', async ({ page }, testInfo) => {
  test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
  test.setTimeout(300_000);
  const steps = ['Register', 'Apply', 'Assignment', 'Technical interview', 'Offer', 'Onboarding', 'Employee', 'Career peak'];
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto('/');
      await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
      await page.getByRole('button', { name: 'Watch the story (60 s)' }).first().click();
      const dialog = page.getByRole('dialog');
      await expect(dialog).toBeVisible();
      for (const [i, step] of steps.entries()) {
        await dialog.getByRole('button', { name: `Go to step ${i + 1}: ${step}` }).click();
        await page.waitForTimeout(2600); // the picture fades in and the card rises
        const scene = dialog.getByTestId(/^story-scene-/);
        await expect(scene.locator('img')).toHaveCount(1); // the picture only: no person or HIRA layer
        await expect(scene.locator('img')).toHaveJSProperty('complete', true);
        await page.screenshot({ path: `screenshots/story/scene-${i + 1}-${size.name}-${scheme}.png` });
      }
      await page.keyboard.press('Escape');
    }
  }
});

/*
 * For recruiters: the Try it buttons and the About me section (D-161), desktop and phone, light and dark, written to
 * screenshots/for-recruiters/. Only with SCREENSHOTS=1.
 */
test('screenshots: for recruiters Try it and About me', async ({ page }, testInfo) => {
  test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
  test.setTimeout(240_000);
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      for (const id of ['try', 'me'] as const) {
        await page.goto(`/for-recruiters#${id}`);
        await expect(page.locator('h1').first()).toBeVisible({ timeout: 15_000 });
        const section = page.locator(`#${id}`);
        await section.scrollIntoViewIfNeeded();
        await page.waitForTimeout(1500); // reveal animations
        if (id === 'try') await expect(section.getByRole('button', { name: /^Try as/ }).first()).toBeVisible();
        await page.screenshot({ path: `screenshots/for-recruiters/${id}-${size.name}-${scheme}.png` });
      }
      // Walk down About me so every row has revealed, then take the whole section.
      const rows = page.locator('#me h3');
      for (let i = 0; i < (await rows.count()); i += 1) await rows.nth(i).scrollIntoViewIfNeeded();
      await page.waitForTimeout(800);
      await page.locator('#me').screenshot({ path: `screenshots/for-recruiters/about-me-${size.name}-${scheme}.png` });
    }
  }
});

/**
 * Find your team (D-163): the strips open the matching jobs. Clicks a department, checks the address, the chip and the
 * scroll to the results, then screenshots the strips and the filtered list, desktop and phone, light and dark, into
 * screenshots/departments/. Only with SCREENSHOTS=1.
 */
test('screenshots: department strips open filtered jobs', async ({ page }, testInfo) => {
  test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
  test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
  test.setTimeout(240_000);
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    for (const size of SIZES) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.goto('/jobs');
      const teams = page.locator('#teams-heading');
      await teams.scrollIntoViewIfNeeded();
      await page.waitForTimeout(1200);
      await page
        .locator('section[aria-labelledby="teams-heading"]')
        .screenshot({ path: `screenshots/departments/strips-${size.name}-${scheme}.png` });
      const strip = page.locator('section[aria-labelledby="teams-heading"] a[data-department]').nth(1);
      const slug = await strip.getAttribute('data-department');
      await strip.click();
      await expect(page).toHaveURL(new RegExp(`department=${slug}`));
      const heading = page.locator('#results-heading');
      await expect(heading).toBeInViewport({ timeout: 10_000 });
      await expect(page.getByRole('button', { name: /^Clear filter: Department/ })).toBeVisible();
      await page.waitForTimeout(800);
      await page.screenshot({ path: `screenshots/departments/filtered-${size.name}-${scheme}.png` });
      await page.goBack();
      await expect(page).not.toHaveURL(/department=/);
    }
  }
});

/**
 * Role dashboards (D-164): every demo role's home, phone and desktop, light and dark, written to
 * screenshots/dashboards/. Only with SCREENSHOTS=1.
 */
for (const who of ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin']) {
  test(`screenshots: ${who} dashboard`, async ({ page }, testInfo) => {
    test.skip(!process.env.SCREENSHOTS, 'Only with SCREENSHOTS=1');
    test.skip(testInfo.project.name !== 'desktop', 'Sets its own sizes; runs once');
    test.setTimeout(180_000);
    await signIn(page, `${who}@demo.example`);
    for (const scheme of ['light', 'dark'] as const) {
      for (const size of SIZES) {
        await page.emulateMedia({ colorScheme: scheme });
        await page.setViewportSize({ width: size.width, height: size.height });
        await page.goto('/dashboard');
        await expect(page.getByTestId('dashboard')).toBeVisible({ timeout: 15_000 });
        await page.waitForLoadState('networkidle').catch(() => undefined);
        await page.waitForTimeout(1400);
        await page.screenshot({ path: `screenshots/dashboards/${who}-${size.name}-${scheme}.png`, fullPage: true });
      }
    }
  });
}
