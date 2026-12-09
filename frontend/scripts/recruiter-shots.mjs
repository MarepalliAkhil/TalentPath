/**
 * npm run shots:recruiters: the product pictures on /for-recruiters (UI Part 3).
 * Runs the one Playwright test that saves them to public/for-recruiters/*.jpg, against the e2e database
 * and its demo data (the suite builds and seeds that database itself; see docs/E2E.md).
 */
import { spawnSync } from 'node:child_process';

const result = spawnSync('npx', ['playwright', 'test', 'e2e/screenshots.spec.ts', '--project=desktop', '-g', 'for recruiters'], {
  stdio: 'inherit',
  shell: process.platform === 'win32',
  env: { ...process.env, RECRUITER_SHOTS: '1' },
});
process.exit(result.status ?? 1);
