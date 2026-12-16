import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { signIn } from './pages';

/**
 * D-172: official candidate emails. The admin email log previews every template (rendered by the
 * server with sample, fictional data) in a sandboxed frame, and the candidate sees their
 * application reference on the dashboard.
 */
test('admin previews every candidate email template on the email log', async ({ page }) => {
  await signIn(page, 'admin@demo.example');
  await page.goto('/admin/outbox');
  const box = page.getByRole('region', { name: 'Candidate email templates' });
  await expect(box.getByTestId('preview-subject')).toContainText(/^Application received: .+ \(Ref APP-\d{4}-\d{5}\)$/);
  const options = await box.getByLabel('Template').locator('option').allInnerTexts();
  expect(options).toEqual([
    'Application received',
    'Shortlisted: online assignment',
    'Interview invitation (with .ics)',
    'HR round invitation (with .ics)',
    'Offer',
    'Onboarding welcome',
    'Not selected (kind rejection)',
    'Stage update',
    'Message from the hiring team',
  ]);
  // With the preview closed the whole page is scanned, as e2e/allPages.spec.ts does for every page.
  const closed = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  expect(closed.violations.map((v) => `${v.id} (${v.nodes.length})`)).toEqual([]);
  await box.getByRole('button', { name: 'Show preview' }).click();
  const frame = page.frameLocator('iframe[title="Preview: Application received"]');
  await expect(frame.getByRole('heading', { name: 'What happens next' })).toBeVisible();
  await expect(frame.getByRole('link', { name: 'Track your application' })).toBeVisible();
  await expect(frame.getByText('fictional company for demonstration')).toBeVisible();
  await box.getByLabel('Template').selectOption({ label: 'Interview invitation (with .ics)' });
  await expect(box.getByText('Attachment: interview.ics')).toBeVisible();
  await expect(page.frameLocator('iframe[title="Preview: Interview invitation (with .ics)"]').getByText('Time zone')).toBeVisible();
  // The page itself must pass. The sandboxed preview frame runs no scripts, so axe cannot be
  // injected into it; it holds sample email HTML, not app UI.
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .exclude('iframe[title^="Preview:"]')
    .analyze();
  expect(results.violations.map((v) => `${v.id} (${v.nodes.length})`)).toEqual([]);
});

test('the candidate sees each application reference on their dashboard', async ({ page }) => {
  await signIn(page, 'candidate@demo.example');
  await expect(page.getByText(/^Reference APP-\d{4}-\d{5}$/).first()).toBeVisible({ timeout: 15_000 });
});
