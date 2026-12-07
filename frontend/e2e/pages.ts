import { expect, type Page } from '@playwright/test';

/** Shared by e2e/design.spec.ts and e2e/screenshots.spec.ts: demo sign-in and each role's main pages. */
export const PASSWORD = process.env.DEMO_PASSWORD ?? 'Demo@Pass2026';
export const WIDTHS = [320, 390, 768, 1280, 1920];

export const PAGES: Record<string, string[]> = {
  anonymous: ['/', '/jobs', '/for-recruiters', '/login', '/register'],
  'candidate@demo.example': ['/candidate', '/candidate/onboarding', '/career'],
  'recruiter@demo.example': ['/recruiter', '/recruiter/jobs', '/hira', '/worktime'],
  'manager@demo.example': ['/manager', '/worktime', '/payroll', '/leave/approvals'],
  'employee@demo.example': ['/employee', '/attendance', '/payroll', '/leave'],
  'hr@demo.example': ['/hr', '/hr/pipeline', '/offers', '/analytics'],
  'admin@demo.example': ['/admin', '/admin/staff', '/payroll', '/admin/audit'],
};

export async function signIn(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password', { exact: false }).first().fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
  const briefing = page.getByRole('dialog', { name: 'HIRA briefing' });
  try {
    await briefing.waitFor({ state: 'visible', timeout: 5_000 });
    await briefing.getByRole('button', { name: 'Close' }).click();
  } catch {
    // no briefing for this role, or already seen
  }
}
