import { expect, test, type Page } from '@playwright/test';
import { signIn } from './pages';

/**
 * D-164: every demo role starts on its own dashboard with real data from the seed, and one inline action per
 * role works end to end through the existing endpoint (click, "Are you sure?", OK, the item leaves the list).
 */
const ROLES = [
  { email: 'candidate@demo.example', path: '/candidate', heading: 'My dashboard' },
  { email: 'recruiter@demo.example', path: '/recruiter', heading: 'Hiring overview' },
  { email: 'manager@demo.example', path: '/manager', heading: 'Team overview' },
  { email: 'employee@demo.example', path: '/employee', heading: 'My workday' },
  { email: 'hr@demo.example', path: '/hr', heading: 'HR overview' },
  { email: 'admin@demo.example', path: '/admin', heading: 'Organisation overview' },
];

for (const role of ROLES) {
  test(`dashboard: ${role.email} lands on ${role.path} with real numbers`, async ({ page }) => {
    await signIn(page, role.email);
    await expect(page).toHaveURL(new RegExp(`${role.path}$`));
    await expect(page.getByRole('heading', { level: 1, name: role.heading })).toBeVisible();
    // At least one KPI above zero: the seed gives every role something to see.
    // The title shows at once; the numbers arrive a moment later from /api/dashboard/home, so wait for them.
    await expect(page.locator('[data-kpi]').first()).toBeVisible({ timeout: 15_000 });
    // Numbers count up from 0 when they first appear, so keep reading until one is above zero.
    await expect
      .poll(async () => (await page.locator('[data-kpi]').allInnerTexts()).some((v) => Number(v.replace(/[^0-9.]/g, '')) > 0), {
        message: 'at least one KPI above zero',
        timeout: 10_000,
      })
      .toBe(true);
    // /dashboard always opens the same page.
    await page.goto('/dashboard');
    await expect(page).toHaveURL(new RegExp(`${role.path}$`));
  });
}

/** Clicks the first item's button whose name starts with `label`, confirms, and checks the item left the list. */
async function inlineAction(page: Page, label: RegExp, ok: RegExp) {
  const needs = page.getByTestId('needs-you');
  const button = needs.getByRole('button', { name: label }).first();
  if ((await button.count()) === 0) test.skip(true, `No "${label.source}" item in this seed`);
  const item = button.locator('xpath=ancestor::li[1]');
  // The same person can have two items (a leave request and an attendance correction), so follow this one by id.
  const id = await item.getAttribute('data-need-id');
  await button.click();
  const dialog = page.getByRole('dialog').filter({ has: page.getByRole('button', { name: ok }) });
  await dialog.getByRole('button', { name: ok }).click();
  await expect(needs.getByRole('status')).toContainText(/^Done:/, { timeout: 15_000 });
  await expect(needs.locator(`li[data-need-id="${id}"]`)).toHaveCount(0);
}

test('dashboard action: recruiter shortlists a new applicant', async ({ page }) => {
  await signIn(page, 'recruiter@demo.example');
  await inlineAction(page, /^Shortlist/, /OK, shortlist/);
});

test('dashboard action: manager approves leave or an attendance correction', async ({ page }) => {
  await signIn(page, 'manager@demo.example');
  await inlineAction(page, /^Approve/, /OK, approve/);
});

test('dashboard action: HR approves an offer or a document', async ({ page }) => {
  await signIn(page, 'hr@demo.example');
  await inlineAction(page, /^Approve/, /OK, approve/);
});

test('dashboard action: admin finalises an HR-approved payroll run', async ({ page }) => {
  await signIn(page, 'admin@demo.example');
  await inlineAction(page, /^Finalise and lock/, /OK, finalise/);
});

test('dashboard action: employee checks in or out from the big button', async ({ page }) => {
  await signIn(page, 'employee@demo.example');
  const card = page.getByRole('region', { name: /Start your day|You are checked in|Done for today/ });
  const button = card.getByRole('button', { name: /Check in|Check out/ });
  if ((await button.count()) === 0) test.skip(true, 'Already checked in and out today');
  const before = await card.getByRole('heading').innerText();
  await button.click();
  await expect(card.getByRole('heading')).not.toHaveText(before, { timeout: 15_000 });
});

test('dashboard action: candidate follows "Your next step"', async ({ page }) => {
  await signIn(page, 'candidate@demo.example');
  const next = page.locator('section[aria-labelledby="next-step-heading"], section[aria-labelledby="today-heading"]');
  await expect(next.first()).toBeVisible();
  const link = next.first().getByRole('link').first();
  const href = await link.getAttribute('href');
  await link.click();
  if (href && !href.startsWith('#')) await expect(page).toHaveURL(new RegExp(href.split('#')[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
});

test("deep link: signing in returns to an allowed page, never to another role's", async ({ page }) => {
  await page.goto('/leave/approvals');
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel('Email').fill('manager@demo.example');
  await page
    .getByLabel('Password', { exact: false })
    .first()
    .fill(process.env.DEMO_PASSWORD ?? 'Demo@Pass2026');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/leave\/approvals$/, { timeout: 15_000 });
  await page.context().clearCookies();
  await page.goto('/login?next=%2Fadmin%2Faudit');
  await page.getByLabel('Email').fill('candidate@demo.example');
  await page
    .getByLabel('Password', { exact: false })
    .first()
    .fill(process.env.DEMO_PASSWORD ?? 'Demo@Pass2026');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/candidate$/, { timeout: 15_000 });
});
