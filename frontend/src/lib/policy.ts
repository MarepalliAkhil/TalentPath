import policyJson from '@shared/policy.json';

export const ROLES = ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'] as const;
export type Role = (typeof ROLES)[number];
export type Principal = Role | 'anonymous';

const routes = policyJson.routes as Record<string, string[]>;
const dashboards = policyJson.dashboards as Record<Role, string>;
const actions = policyJson.actions as Record<string, { roles: string[] }>;

function expand(tokens: string[]): Principal[] {
  const out = new Set<Principal>();
  for (const token of tokens) {
    if (token === 'any') {
      ROLES.forEach((r) => out.add(r));
      out.add('anonymous');
    } else if (token === 'authenticated') {
      ROLES.forEach((r) => out.add(r));
    } else {
      out.add(token as Principal);
    }
  }
  return [...out];
}

/** Deny by default: a route that is not in shared/policy.json is not visitable. */
export function canVisit(route: string, role: Role | null): boolean {
  const tokens = routes[route];
  if (!tokens) return false;
  return expand(tokens).includes(role ?? 'anonymous');
}

/**
 * The policy route key a concrete path belongs to ("/offers/7f3a" -> "/offers/:id"), or null.
 * Static routes win over ones with parameters, so "/recruiter/jobs/new" never matches ":id".
 */
export function matchRoute(path: string): string | null {
  const clean = path.split(/[?#]/)[0].replace(/\/+$/, '') || '/';
  if (routes[clean]) return clean;
  const parts = clean.split('/');
  const candidates = Object.keys(routes).filter((key) => {
    const keyParts = key.split('/');
    return keyParts.length === parts.length && keyParts.every((k, i) => (k.startsWith(':') ? parts[i] !== '' : k === parts[i]));
  });
  // Fewest parameters first.
  candidates.sort((a, b) => (a.match(/:/g)?.length ?? 0) - (b.match(/:/g)?.length ?? 0));
  return candidates[0] ?? null;
}

/** Whether a role may call an API action (shared/policy.json "actions"); deny by default. */
export function canAct(action: string, role: Role | null): boolean {
  const entry = actions[action];
  if (!entry) return false;
  return expand(entry.roles).includes(role ?? 'anonymous');
}

export function dashboardFor(role: Role): string {
  return dashboards[role] ?? '/';
}

export function isRole(value: unknown): value is Role {
  return typeof value === 'string' && (ROLES as readonly string[]).includes(value);
}
