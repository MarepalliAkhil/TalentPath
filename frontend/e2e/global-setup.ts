import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

/*
 * Playwright global setup: a private backend and database for the suite.
 *
 *  1. E2E_DATABASE_URL (default: the Docker database server, database "talentpath_e2e") is dropped and
 *     created empty. The name must end in "_e2e", so the development database cannot be reset by mistake.
 *  2. `migrate` and `seed --reset` run against it.
 *  3. Django starts on E2E_API_PORT (default 8001) with DATABASE_URL pointing at that database; the frontend
 *     dev server (playwright.config.ts) proxies to it. Your normal backend on :8000 is never used.
 *  4. Emails stay in the outbox (EMAIL_PROVIDER=console), whatever backend/.env says.
 *
 * Every run therefore starts from the same fresh data. See docs/E2E.md.
 */
export const E2E_API_PORT = Number(process.env.E2E_API_PORT ?? 8001);
export const E2E_WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 5174);
const DEFAULT_URL = 'postgres://talentpath:talentpath@127.0.0.1:55432/talentpath_e2e';

const backendDir = resolve(fileURLToPath(new URL('.', import.meta.url)), '..', '..', 'backend');
/** E2E_PYTHON, else the backend's virtual environment (backend\\.venv), else `python` on the PATH. */
function findPython(): string {
  if (process.env.E2E_PYTHON) return process.env.E2E_PYTHON;
  for (const candidate of [resolve(backendDir, '.venv', 'Scripts', 'python.exe'), resolve(backendDir, '.venv', 'bin', 'python')]) {
    if (existsSync(candidate)) return candidate;
  }
  return 'python';
}
const python = findPython();

function backendEnv(databaseUrl: string): NodeJS.ProcessEnv {
  return {
    ...process.env,
    DATABASE_URL: databaseUrl, // real environment variables win over backend/.env
    DEMO_MODE: 'true',
    EMAIL_PROVIDER: 'console',
    EMAIL_HOST_PASSWORD: '',
    EMAIL_API_KEY: '',
    THROTTLE_LOGIN: '1000/min',
    THROTTLE_HIRA: '1000/min',
    THROTTLE_SCHEDULE_LINK: '1000/min',
    THROTTLE_CONTACT: '1000/hour',
    SITE_URL: `http://localhost:${E2E_WEB_PORT}`,
    CSRF_TRUSTED_ORIGINS: `http://localhost:${E2E_WEB_PORT}`,
    WS_ALLOWED_ORIGINS: `http://localhost:${E2E_WEB_PORT}`,
    PYTHONUNBUFFERED: '1',
    // Quiet hours (D-178) hold notifications at night; the tests must not depend on the time of day.
    QUIET_HOURS_ENABLED: 'false',
  };
}

function run(args: string[], env: NodeJS.ProcessEnv, label: string) {
  console.log(`[e2e setup] ${label} (${python})`);
  const result = spawnSync(python, args, { cwd: backendDir, env, encoding: 'utf8' });
  if (result.status !== 0) {
    throw new Error(
      `[e2e setup] "${label}" failed (exit ${result.status}).\n${result.stdout ?? ''}\n${result.stderr ?? ''}\n` +
        'Is Docker running (docker compose up -d db)? Is that Python the one with the backend requirements (set E2E_PYTHON if not)?',
    );
  }
}

async function waitForApi(port: number, child: ChildProcess) {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error('[e2e setup] the test backend exited early; see its output above.');
    try {
      const response = await fetch(`http://127.0.0.1:${port}/api/demo/config`);
      if (response.status < 500) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 750));
  }
  throw new Error(`[e2e setup] the test backend did not answer on port ${port} within 90 s.`);
}

export default async function globalSetup() {
  const databaseUrl = process.env.E2E_DATABASE_URL ?? DEFAULT_URL;
  const env = backendEnv(databaseUrl);

  run(['e2e_database.py', databaseUrl], env, 'recreating the empty e2e database');
  run(['manage.py', 'migrate', '--noinput'], env, 'migrate');
  run(['manage.py', 'seed', '--reset'], env, 'seed --reset');

  console.log(`[e2e setup] starting the test backend on :${E2E_API_PORT}`);
  const server = spawn(python, ['manage.py', 'runserver', `127.0.0.1:${E2E_API_PORT}`, '--noreload'], {
    cwd: backendDir,
    env,
    stdio: 'inherit',
  });
  await waitForApi(E2E_API_PORT, server);

  return async () => {
    if (server.pid === undefined || server.exitCode !== null) return;
    if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(server.pid), '/T', '/F']);
    else server.kill('SIGTERM');
  };
}
