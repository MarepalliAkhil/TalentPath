import type { Page } from '@playwright/test';

/**
 * Fails a test on any 4xx or 5xx API response, except the intended ones below. Data that does not load
 * (a wrong endpoint, a role without permission, a serializer error) shows up here instead of as a quietly
 * empty page.
 */
export type Expected = { method?: string; path: RegExp; status: number };

/** While signed out the app asks who is signed in (401), then tries a refresh (401): that is how it knows. */
export const SIGNED_OUT: Expected[] = [
  { method: 'GET', path: /^\/api\/auth\/me$/, status: 401 },
  { method: 'POST', path: /^\/api\/auth\/refresh$/, status: 401 },
];

export function watchApi(page: Page, expected: Expected[] = []) {
  const errors: string[] = [];
  let where = '';
  page.on('response', (response) => {
    const url = new URL(response.url());
    if (!url.pathname.startsWith('/api/')) return;
    const status = response.status();
    if (status < 400) return;
    const method = response.request().method();
    const allowed = expected.some((e) => e.status === status && e.path.test(url.pathname) && (!e.method || e.method === method));
    if (!allowed) errors.push(`${where}: ${status} ${method} ${url.pathname}${url.search}`);
  });
  return {
    errors,
    /** Label the following responses with the page being checked. */
    at(path: string) {
      where = path;
    },
  };
}
