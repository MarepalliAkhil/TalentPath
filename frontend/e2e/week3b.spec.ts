import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

/*
 * Week 3B walkthrough against fresh demo data (python manage.py seed --reset):
 * HR completes the joiner's onboarding (documents already reviewed), sign in as the new employee, finish a checklist item,
 * apply for leave on a day the team is already short (clash warning), the manager
 * approves, and Ask HIRA shows the balance. The serial flow changes data, so it runs
 * once (desktop) and skips itself when onboarding was already completed.
 */
const PASSWORD = process.env.DEMO_PASSWORD ?? 'Demo@Pass2026';
const JOINER = 'joiner@demo.example';
const JOINER_NAME = 'Ishaan Malhotra';

async function signIn(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password', { exact: false }).first().fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 15_000 });
}

/** Sign in as the joiner; skip the rest of the flow when the hire has not happened. */
async function signInAsJoiner(page: Page) {
  await signIn(page, JOINER);
  test.skip(/\/candidate/.test(page.url()), 'The demo joiner has not been hired yet (run: python manage.py seed --reset)');
}

async function closeBriefing(page: Page) {
  const dialog = page.getByRole('dialog', { name: 'HIRA briefing' });
  try {
    await dialog.waitFor({ state: 'visible', timeout: 8_000 });
  } catch {
    return;
  }
  await dialog.getByRole('button', { name: 'Close' }).click();
  await expect(dialog).toBeHidden();
}

async function expectAccessible(page: Page) {
  await expect(page.locator('h1')).toHaveCount(1);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, 'no horizontal page scrolling').toBeLessThanOrEqual(0);
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(results.violations.map((v) => `${v.id} (${v.nodes.length})`)).toEqual([]);
}

async function apiGet<T>(request: APIRequestContext, path: string): Promise<T | null> {
  const response = await request.get(`/api${path}`);
  return response.ok() ? ((await response.json()) as T) : null;
}

type Calendar = {
  days: { date: string; kind: string }[];
  entries: { employee: string; start: string; end: string }[];
  team: { members: unknown[] };
};

/** The working day (from the joining date on) in the next two months on which most teammates are already off. */
async function busiestDay(request: APIRequestContext): Promise<string | null> {
  const me = await apiGet<{ employee: { joined_on: string } }>(request, '/onboarding/me');
  const now = new Date(Date.now() + 330 * 60_000);
  const months = [0, 1].map((d) => {
    const m = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + d, 1));
    return m.toISOString().slice(0, 7);
  });
  const today = now.toISOString().slice(0, 10);
  const from = me && me.employee.joined_on > today ? me.employee.joined_on : today;
  let best: { day: string; off: number } | null = null;
  for (const month of months) {
    const cal = await apiGet<Calendar>(request, `/team-calendar?month=${month}`);
    if (!cal) continue;
    for (const d of cal.days) {
      if (d.kind !== 'working' || d.date <= from) continue;
      const off = new Set(cal.entries.filter((e) => e.start <= d.date && d.date <= e.end).map((e) => e.employee)).size;
      if (!best || off > best.off) best = { day: d.date, off };
    }
  }
  return best && best.off >= 2 ? best.day : null;
}

const desktopOnly = () => test.skip(test.info().project.name !== 'desktop', 'Changes shared data; runs once');

test.describe.serial('Complete onboarding to first leave', () => {
  test('hr reviews the joining documents and completes onboarding with OK', async ({ page }) => {
    desktopOnly();
    await signIn(page, 'hr@demo.example');
    await closeBriefing(page);
    await page.goto('/hr/pipeline');
    await expect(page.getByRole('heading', { level: 1, name: 'Hiring pipeline' })).toBeVisible();
    await page.getByRole('tab', { name: /^Onboarding/ }).click();
    const row = page.getByRole('link', { name: JOINER_NAME });
    // Wait for the queue (anyone in it, or the empty message), then skip if the demo joiner moved on.
    const panel = page.getByRole('tabpanel');
    await expect(panel.getByRole('link').first().or(panel.getByText('Nobody here right now'))).toBeVisible();
    test.skip(
      (await row.count()) === 0,
      'The demo joiner is not at Onboarding (already an employee, or run: python manage.py seed --reset)',
    );
    await row.click();
    await expect(page.getByRole('heading', { level: 1, name: JOINER_NAME })).toBeVisible();
    const docs = page.getByRole('region', { name: 'Joining documents' });
    await expect(docs).toBeVisible();
    await expect(docs.getByText(/Will submit after joining|After joining/).first()).toBeVisible();
    const section = page.getByRole('region', { name: 'Complete onboarding' });
    const complete = section.getByRole('button', { name: 'Complete onboarding' });
    await expect(complete).toBeEnabled();
    await expectAccessible(page);
    await complete.click();
    const dialog = page.getByRole('dialog', { name: 'Complete onboarding?' });
    await expect(dialog).toContainText('welcome email');
    await dialog.getByRole('button', { name: 'OK, complete' }).click();
    await expect(page.getByText(/is now an employee: LW\d+/)).toBeVisible();
    await page.getByRole('link', { name: 'See the onboarding checklist' }).click();
    await expect(page.getByRole('heading', { level: 1, name: `Onboarding: ${JOINER_NAME}` })).toBeVisible();
    await expect(page.getByRole('progressbar')).toBeVisible();
  });

  test('the new employee sees the welcome page and finishes a checklist item', async ({ page }) => {
    desktopOnly();
    await signInAsJoiner(page);
    await expect(page.getByRole('heading', { level: 1, name: /Welcome to Lumina Works, Ishaan/ })).toBeVisible();
    await expect(page.getByText('Your buddy', { exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Your first week' })).toBeVisible();
    const ack = page.getByRole('button', { name: /I have read and accept: Read and acknowledge the code of conduct/ });
    if (await ack.count()) {
      await ack.click();
      await expect(ack).toHaveCount(0);
    }
    await expect(page.getByText(/Read and acknowledge the code of conduct \(done\)/)).toBeAttached();
    await expectAccessible(page);
  });

  test('applying for leave on a busy day shows the clash warning, and it is not blocked', async ({ page }) => {
    desktopOnly();
    await signInAsJoiner(page);
    const day = await busiestDay(page.request);
    test.skip(!day, 'No day where the team is already short');
    await page.goto('/leave');
    await expect(page.getByRole('heading', { level: 1, name: 'Leave' })).toBeVisible();
    await page.getByLabel(/Leave type/).selectOption('casual');
    await page.getByLabel(/^From/).fill(day!);
    await expect(page.getByTestId('days-counted')).toHaveText('1 day');
    await expect(page.getByText(/are already off on/)).toBeVisible();
    await expect(page.getByText(/you can still go ahead/)).toBeVisible();
    await page.getByRole('button', { name: 'Apply for 1 day' }).click();
    await expect(page.getByText(/Sent for approval/)).toBeVisible();
  });

  test('the reporting manager approves, seeing the same warning', async ({ page }) => {
    desktopOnly();
    await signIn(page, 'manager@demo.example');
    await closeBriefing(page);
    await page.goto('/leave/approvals');
    await expect(page.getByRole('heading', { level: 1, name: 'Approvals' })).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: /^Leave \(/ })).toBeVisible();
    const approve = page.getByRole('button', { name: `Approve leave for ${JOINER_NAME}` });
    test.skip((await approve.count()) === 0, 'Nothing waiting for the manager from the joiner');
    await expect(page.getByText(/are already off on/).first()).toBeVisible();
    await approve.first().click();
    await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();
    await expect(page.getByText(`Approved: ${JOINER_NAME}.`)).toBeVisible();
  });

  test('Ask HIRA answers the leave balance from the employee’s own data', async ({ page }) => {
    desktopOnly();
    await signInAsJoiner(page);
    await page.getByRole('button', { name: /Ask HIRA/ }).click();
    const panel = page.getByRole('dialog', { name: 'Ask HIRA' });
    await panel.getByLabel('Your question').fill('how many leaves do i have left');
    await panel.getByRole('button', { name: 'Send' }).click();
    await expect(panel.getByText(/Available now: Casual leave/)).toBeVisible();
    await expect(panel.getByRole('table', { name: 'Your leave balances' })).toBeVisible();
  });
});

test.describe('week 3B screens are accessible', () => {
  for (const path of ['/leave', '/leave/approvals', '/team-calendar', '/attendance', '/hr/policies']) {
    test(`employee ${path}`, async ({ page }) => {
      await signIn(page, 'employee@demo.example');
      await page.goto(path);
      await expect(page.locator('h1')).toBeVisible();
      await page.waitForLoadState('networkidle');
      await expectAccessible(page);
    });
  }

  test('hr onboarding and HR settings', async ({ page }) => {
    await signIn(page, 'hr@demo.example');
    await closeBriefing(page);
    for (const path of ['/onboarding', '/hr/settings']) {
      await page.goto(path);
      await expect(page.locator('h1')).toBeVisible();
      await page.waitForLoadState('networkidle');
      await expectAccessible(page);
    }
  });
});
