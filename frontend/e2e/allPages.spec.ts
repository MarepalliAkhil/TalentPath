import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { SIGNED_OUT, watchApi } from './apiErrors';
import { PASSWORD } from './pages';

/*
 * Prompt 7: every page of every role (every route in shared/policy.json without an :id), on a phone and a
 * desktop, light and dark: one h1, no sideways scrolling, axe clean (colour contrast on glass included),
 * and no failing API call. design.spec.ts covers the main pages at all five widths.
 */
const policy = JSON.parse(readFileSync(new URL('../../shared/policy.json', import.meta.url), 'utf8')) as {
  routes: Record<string, string[]>;
};
type Role = 'anonymous' | 'candidate' | 'recruiter' | 'manager' | 'employee' | 'hr' | 'admin';
const PUBLIC = ['/', '/jobs', '/login', '/register', '/forgot-password', '/for-recruiters', '/terms', '/privacy'];
const SKIP = new Set(['/reset-password', '/demo-inbox']);

function pagesFor(role: Role): string[] {
  const routes = Object.entries(policy.routes)
    .filter(([route]) => !route.includes(':') && !SKIP.has(route))
    .filter(([, roles]) => roles.includes('any') || (role !== 'anonymous' && (roles.includes('authenticated') || roles.includes(role))))
    .map(([route]) => route);
  return role === 'anonymous' ? [...new Set([...PUBLIC, ...routes])] : routes;
}

const ROLES: Role[] = ['anonymous', 'candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'];

for (const role of ROLES) {
  test(`every ${role} page: glass is accessible and no API call fails`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'Sets its own viewport sizes; runs once');
    test.setTimeout(600_000);
    if (role !== 'anonymous') {
      await page.goto('/login');
      await page.getByLabel('Email').fill(`${role}@demo.example`);
      await page.getByLabel('Password', { exact: false }).first().fill(PASSWORD);
      await page.getByRole('button', { name: 'Sign in' }).click();
      await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
    }
    const api = watchApi(page, role === 'anonymous' ? SIGNED_OUT : []);
    const problems: string[] = [];
    for (const path of pagesFor(role)) {
      for (const scheme of ['light', 'dark'] as const) {
        for (const width of [390, 1280]) {
          const where = `${path} ${width}px ${scheme}`;
          api.at(where);
          await page.emulateMedia({ colorScheme: scheme });
          await page.setViewportSize({ width, height: 900 });
          await page.goto(path);
          await expect(page.locator('h1').first(), `${where} shows its heading`).toBeVisible({ timeout: 15_000 });
          try {
            await page.waitForLoadState('networkidle', { timeout: 10_000 });
          } catch {
            // pages that poll never go fully idle
          }
          // The briefing and the tour are dialogs over the page; they have their own checks.
          for (const name of ['HIRA briefing']) {
            const dialog = page.getByRole('dialog', { name });
            if (await dialog.count()) await dialog.getByRole('button', { name: 'Close' }).click();
          }
          if ((await page.locator('h1').count()) !== 1) problems.push(`${where}: ${await page.locator('h1').count()} h1`);
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
          if (overflow > 0) problems.push(`${where}: scrolls sideways by ${overflow}px`);
          const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
          for (const v of axe.violations)
            problems.push(
              `${where}: ${v.id} (${v.nodes
                .map((n) => n.target.join(' '))
                .slice(0, 3)
                .join(' | ')})`,
            );
        }
      }
    }
    expect(problems).toEqual([]);
    expect(api.errors, 'API calls that failed').toEqual([]);
  });
}
