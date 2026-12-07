import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests. e2e/global-setup.ts builds a private database (talentpath_e2e), seeds it and starts a
 * private backend on :8001; the frontend dev server below (port 5174) proxies to it. Nothing here touches
 * your normal backend on :8000 or its database. See docs/E2E.md.
 */
const webPort = Number(process.env.E2E_WEB_PORT ?? 5174);
const apiPort = Number(process.env.E2E_API_PORT ?? 8001);

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  // Many tests change the shared demo data (move a card, hire, approve). One worker runs them in a fixed
  // order against one fresh database, so a test never races another for the same record.
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: Number(process.env.E2E_WORKERS ?? 1),
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? `http://localhost:${webPort}`,
    trace: 'retain-on-failure',
    // The glass UI (Prompt 6) then renders animated parts in their final state, so axe never measures a
    // half-faded element. e2e/screenshots.spec.ts turns motion back on for the review pictures.
    reducedMotion: 'reduce',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    {
      name: 'mobile-390',
      use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
    },
  ],
  webServer: {
    command: `npm run dev -- --port ${webPort} --strictPort`,
    url: `http://localhost:${webPort}`,
    // Never reuse a server that might proxy to the development backend.
    reuseExistingServer: false,
    env: { VITE_API_PROXY: `http://localhost:${apiPort}` },
    timeout: 90_000,
  },
});
