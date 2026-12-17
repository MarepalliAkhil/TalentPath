import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect, test, type LaunchOptions } from '@playwright/test';
import { signIn } from './pages';

/**
 * D-175: the TalentPath browser extension, built and loaded into Chromium.
 * A recruiter makes a pairing code on their profile, the extension exchanges it for a device token,
 * and then shortlists a new application from the popup's Actions tab (with its confirmation step).
 *
 * Needs the extension's packages once: `cd extension && npm install`. The test builds the extension
 * for this dev server (http://localhost:5174) into extension/dist-e2e before it starts.
 */
const here = fileURLToPath(new URL('.', import.meta.url));
const extensionRoot = resolve(here, '../../extension');
const built = join(extensionRoot, 'dist-e2e');

/** D-182: Chrome's ID for a public key (what the manifest "key" fixes on every computer). */
function idFromKey(): string {
  const key = readFileSync(join(extensionRoot, 'manifest-key.txt'), 'utf8').trim();
  const hex = createHash('sha256').update(Buffer.from(key, 'base64')).digest('hex').slice(0, 32);
  return [...hex].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join('');
}

test.describe('browser extension', () => {
  test('pairs from the profile and shortlists an application from the popup', async ({ browserName }, info) => {
    test.skip(browserName !== 'chromium' || info.project.name !== 'desktop', 'Runs once, in Chromium');
    test.setTimeout(240_000); // builds the extension first
    if (!existsSync(join(extensionRoot, 'node_modules'))) {
      throw new Error('Install the extension packages first: cd extension && npm install');
    }
    // Run Vite's build script directly with this Node (no npm, no shell).
    execFileSync(process.execPath, ['scripts/build.mjs', '--site', 'http://localhost:5174', '--out', 'dist-e2e', '--no-zip'], {
      cwd: extensionRoot,
      stdio: 'inherit',
    });
    const use = info.project.use as { baseURL?: string; launchOptions?: LaunchOptions };
    const launch = use.launchOptions ?? {};
    // Extensions need full Chromium: the default headless shell cannot load them (Playwright 1.49+),
    // so the "chromium" channel (new headless mode) is used unless a browser path is configured.
    const context = await chromium.launchPersistentContext(mkdtempSync(join(tmpdir(), 'tp-ext-')), {
      ...(launch.executablePath ? {} : { channel: 'chromium' }),
      ...launch,
      headless: true,
      baseURL: use.baseURL,
      args: [...(launch.args ?? []), `--disable-extensions-except=${built}`, `--load-extension=${built}`],
    });
    try {
      let [worker] = context.serviceWorkers();
      worker ??= await context.waitForEvent('serviceworker', { timeout: 30_000 });
      const extensionId = new URL(worker.url()).host;
      expect(extensionId).toBe(idFromKey()); // D-182: the same ID on every computer

      // 1. The recruiter makes a pairing code on their profile.
      const site = await context.newPage();
      // D-182: the website serves the production zip and its version file.
      const zip = await site.request.get('/downloads/talentpath-extension.zip');
      expect(zip.status()).toBe(200);
      expect((await zip.body()).subarray(0, 2).toString()).toBe('PK');
      const info = await (await site.request.get('/downloads/talentpath-extension.json')).json();
      expect(info).toMatchObject({ id: idFromKey(), site: 'https://talentpath-akhil.vercel.app' });
      await signIn(site, 'recruiter@demo.example');
      await site.goto('/profile');
      await site.getByRole('button', { name: 'Connect browser extension' }).click();
      const code = (await site.getByTestId('pair-code').innerText()).trim();
      expect(code).toMatch(/^\d{6}$/);

      // 2. The extension's popup exchanges it for a device token.
      const popup = await context.newPage();
      await popup.goto(`chrome-extension://${extensionId}/popup.html`);
      await expect(popup.getByRole('form', { name: 'Connect this browser' })).toBeVisible();
      await expect(popup.getByLabel('TalentPath address')).toHaveValue('http://localhost:5174');
      await popup.getByLabel('Name for this browser').fill('Chrome on the e2e runner');
      await popup.getByLabel('Pairing code').fill(code);
      await popup.getByRole('button', { name: 'Connect' }).click();
      await expect(popup.getByRole('tab', { name: /Notifications/ })).toBeVisible({ timeout: 15_000 });
      await expect(popup.getByText(/· Recruiter$/)).toBeVisible();
      await expect(popup.getByRole('tab', { name: /Leads/ })).toBeVisible(); // recruiters and HR only

      // The code works once: the profile now lists the device.
      await site.reload();
      await expect(site.getByRole('list', { name: 'Connected devices' }).getByText('Chrome on the e2e runner')).toBeVisible();

      // 3. One quick action, with its confirmation step.
      await popup.getByRole('tab', { name: /Actions/ }).click();
      const section = popup.getByRole('region', { name: 'New applications' });
      const first = section.getByRole('listitem').first();
      const title = (await first.locator('.title').innerText()).trim();
      await first.getByRole('button', { name: `Shortlist: ${title}` }).click();
      const confirm = popup.getByRole('group', { name: 'Confirm Shortlist' });
      await expect(confirm).toBeVisible();
      await confirm.getByRole('button', { name: 'Yes, shortlist' }).click();
      await expect(popup.getByText('Shortlisted.').first()).toBeVisible();

      // Keyboard: the tabs move with the arrow keys.
      await popup.getByRole('tab', { name: /Actions/ }).focus();
      await popup.keyboard.press('ArrowRight');
      await expect(popup.getByRole('tab', { name: /Messages/ })).toHaveAttribute('aria-selected', 'true');

      // D-186: "Pop out" opens TalentPath's own window (what a pop-up click opens), usable beside any website.
      const toolbar = await context.newPage();
      await toolbar.goto(`chrome-extension://${extensionId}/popup.html`);
      const [win] = await Promise.all([
        context.waitForEvent('page', { predicate: (p) => p.url().includes('popup.html?window=1') }),
        toolbar.getByRole('button', { name: 'Pop out' }).click(),
      ]);
      await expect(win.getByText(/· Recruiter$/)).toBeVisible({ timeout: 15_000 });
      await expect(win.getByRole('button', { name: 'Pop out' })).toHaveCount(0);
      // A message pop-up opens the window at that conversation.
      const threads = (await (await site.request.get('/api/messages/threads')).json()) as { results: { id: string; subject: string }[] };
      if (threads.results.length) {
        const thread = threads.results[0];
        await win.goto(`chrome-extension://${extensionId}/popup.html?window=1&thread=${thread.id}`);
        await expect(win.getByRole('textbox').first()).toBeVisible({ timeout: 15_000 });
        await expect(win.getByText(thread.subject).first()).toBeVisible();
      }
      await win.close();

      // 4. Sign out revokes the token: the profile shows no active device.
      await popup.getByRole('tab', { name: /Settings/ }).click();
      await popup.getByRole('button', { name: 'Sign out' }).click();
      await popup.getByRole('button', { name: 'Yes, sign out and disconnect' }).click();
      await expect(popup.getByRole('form', { name: 'Connect this browser' })).toBeVisible();
      await site.reload();
      await expect(site.getByRole('list', { name: 'Connected devices' })).toHaveCount(0);
    } finally {
      await context.close();
    }
  });
});
