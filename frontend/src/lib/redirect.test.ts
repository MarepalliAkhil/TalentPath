import { describe, expect, it } from 'vitest';
import { matchRoute } from './policy';
import { allowedNext, landingFor, safeNext } from './redirect';

describe('sign-in redirect', () => {
  it('keeps same-site paths', () => {
    expect(safeNext('/leave/approvals?tab=mine')).toBe('/leave/approvals?tab=mine');
    expect(safeNext(null)).toBeNull();
  });

  it('refuses other sites, including the backslash and control-character tricks', () => {
    for (const bad of ['https://evil.example', '//evil.example', '/\\evil.example', '/\\/evil.example', '/\t/evil.example', 'leave']) {
      expect(safeNext(bad), bad).toBeNull();
    }
  });
});

describe('allowedNext (D-164)', () => {
  it('keeps a page the role may open, with its query', () => {
    expect(allowedNext('/leave/approvals?tab=mine', 'manager')).toBe('/leave/approvals?tab=mine');
    expect(allowedNext('/offers/7f3a', 'hr')).toBe('/offers/7f3a');
    expect(allowedNext('/assignment/abc123', 'candidate')).toBe('/assignment/abc123');
    expect(allowedNext('/schedule/tok', 'candidate')).toBe('/schedule/tok');
  });

  it('drops pages for another role, unknown pages and other sites', () => {
    expect(allowedNext('/admin/audit', 'candidate')).toBeNull();
    expect(allowedNext('/recruiter/jobs/new', 'employee')).toBeNull();
    expect(allowedNext('/no-such-page', 'admin')).toBeNull();
    expect(allowedNext('//evil.example', 'admin')).toBeNull();
    expect(allowedNext('/dashboard', 'admin')).toBeNull();
  });

  it('lands on the dashboard otherwise', () => {
    expect(landingFor({ role: 'hr', dashboard: '/hr' }, null)).toBe('/hr');
    expect(landingFor({ role: 'hr', dashboard: '/hr' }, '/hr/pipeline')).toBe('/hr/pipeline');
  });

  it('matches static routes before ones with parameters', () => {
    expect(matchRoute('/recruiter/jobs/new')).toBe('/recruiter/jobs/new');
    expect(matchRoute('/recruiter/jobs/9/edit')).toBe('/recruiter/jobs/:id/edit');
  });
});
