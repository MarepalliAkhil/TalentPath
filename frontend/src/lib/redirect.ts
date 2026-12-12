import { canVisit, matchRoute, type Role } from './policy';

/**
 * The `?next=` path after sign-in. Only same-site paths are allowed: it must start with one "/",
 * and backslashes and control characters are refused, because browsers read `/\evil.example`
 * as `//evil.example` (another site). That closes the open-redirect pattern behind
 * GHSA-wrjc-x8rr-h8h6 without a major react-router upgrade.
 */
export function safeNext(next: string | null): string | null {
  if (!next || !next.startsWith('/') || next.startsWith('//')) return null;
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f]/.test(next)) return null;
  return next;
}

/**
 * Where to go after signing in (D-164): the `next` page when it is a same-site path to a page this role
 * may open (an emailed link, or a deep link that sent the person to sign in), otherwise their dashboard.
 * Unknown pages and pages for another role go to the dashboard, so `next` can never be an open redirect
 * or a way to land on a page the person cannot use.
 */
export function allowedNext(next: string | null, role: Role): string | null {
  const safe = safeNext(next);
  if (!safe) return null;
  const route = matchRoute(safe);
  if (!route || route === '/dashboard') return null;
  return canVisit(route, role) ? safe : null;
}

export function landingFor(user: { role: Role; dashboard: string }, next: string | null): string {
  return allowedNext(next, user.role) ?? user.dashboard;
}
