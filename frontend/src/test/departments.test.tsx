import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axe from 'axe-core';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AboutMe, projectUrl } from '@/components/AboutMe';
import { DEPARTMENT_LOOKS, departmentVisual } from '@/lib/departments';
import { departmentSources } from '@/lib/images';
import aboutJson from '@shared/about-me.json';
import { job, page, publicApi } from './fixtures';
import { axeViolations, renderApp, renderWith } from './utils';

/** Department cards open the matching jobs, strip images and labels, About me projects, footer brand. */

const FINANCE = { ...job, slug: 'finance-analyst-hyderabad', title: 'Finance Analyst' };
const ENGINEER = { ...job, slug: 'backend-engineer-hyderabad', title: 'Backend Engineer' };
const STATS = {
  open_roles: 2,
  companies_hiring: 1,
  new_this_week: 1,
  median_days_to_hire: null,
  hires_counted: 0,
  departments: [
    { slug: 'engineering', name: 'Engineering', open_roles: 1 },
    { slug: 'finance', name: 'Finance', open_roles: 1 },
    { slug: 'platform-security', name: 'Platform & Security', open_roles: 0 },
  ],
};
const DEPARTMENTS = [
  { id: 'd1', name: 'Engineering', slug: 'engineering' },
  { id: 'd2', name: 'Finance', slug: 'finance' },
  { id: 'd3', name: 'Platform & Security', slug: 'platform-security' },
];

/** A fetch that filters /api/public/jobs by ?department= the way the real API does. */
function mockJobsFetch() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, 'http://x');
    let body: unknown;
    if (url.pathname === '/api/public/jobs') {
      const dept = url.searchParams.get('department');
      body = page(dept === 'finance' ? [FINANCE] : dept === 'platform-security' ? [] : [ENGINEER, FINANCE]);
    } else if (url.pathname === '/api/public/stats') body = STATS;
    else if (url.pathname === '/api/departments') body = DEPARTMENTS;
    else body = (publicApi as Record<string, unknown>)[url.pathname] ?? {};
    return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const results = () => within(screen.getByTestId('job-results'));
const scrollIntoView = vi.fn();
beforeEach(() => {
  scrollIntoView.mockClear();
  Element.prototype.scrollIntoView = scrollIntoView;
});
afterEach(() => vi.unstubAllGlobals());

describe('department strips open the matching jobs', () => {
  it('a strip click filters the list, scrolls to the results and shows a clearable chip', async () => {
    mockJobsFetch();
    renderApp('/jobs');
    await waitFor(() => expect(results().getByText('Backend Engineer')).toBeInTheDocument());
    expect(results().getByText('Finance Analyst')).toBeInTheDocument();

    await userEvent.click(await screen.findByRole('link', { name: /^Finance ?: 1 open role$/ }));

    await waitFor(() => expect(results().queryByText('Backend Engineer')).not.toBeInTheDocument());
    expect(results().getByText('Finance Analyst')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Clear filter: Department Finance' })).toHaveTextContent('Department: Finance');
    expect(screen.getByRole('heading', { level: 2, name: 'Roles in Finance' })).toBeInTheDocument();
    expect(screen.getByLabelText('Department')).toHaveValue('finance');
    expect(results().getAllByRole('link', { name: /Apply with HIRA/ }).length).toBeGreaterThan(0);
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
    expect(await axeViolations()).toEqual([]);
  });

  it('?department= on page load filters and scrolls', async () => {
    mockJobsFetch();
    renderApp('/jobs?department=finance');
    await waitFor(() => expect(results().getByText('Finance Analyst')).toBeInTheDocument());
    expect(results().queryByText('Backend Engineer')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Clear filter: Department Finance' })).toBeInTheDocument();
    expect(scrollIntoView).toHaveBeenCalled();
  });

  it('the clear chip resets the filter and brings every job back', async () => {
    mockJobsFetch();
    renderApp('/jobs?department=finance');
    await userEvent.click(await screen.findByRole('button', { name: 'Clear filter: Department Finance' }));
    await waitFor(() => expect(results().getByText('Backend Engineer')).toBeInTheDocument());
    expect(results().getByText('Finance Analyst')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Clear filter: Department/ })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Department')).toHaveValue('');
  });

  it('an empty department says so and links to all jobs', async () => {
    mockJobsFetch();
    renderApp('/jobs?department=platform-security');
    expect(await screen.findByText('No open roles in Platform & Security right now')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'see all open jobs' })).toHaveAttribute('href', '/jobs');
  });

  it('every strip is a link named by its full department name; collapsed strips show the whole name', async () => {
    mockJobsFetch();
    renderApp('/jobs');
    const link = await screen.findByRole('link', { name: /^Platform & Security ?: 0 open roles$/ });
    expect(link).toHaveAttribute('href', '/jobs?department=platform-security');
    // Strip 0 is open; the other two are collapsed and carry the full name, rotated, with no truncation class.
    const vertical = screen.getAllByTestId('strip-vertical-name').map((n) => n.childNodes[0]?.textContent);
    expect(vertical).toEqual(['Finance', 'Platform & Security']);
    for (const n of screen.getAllByTestId('strip-vertical-name')) expect(n.className).not.toContain('truncate');
    expect(within(link).getByTestId('strip-vertical-name')).toBeInTheDocument();
  });
  it('each strip link is named by its visible words (axe label-content-name-mismatch)', async () => {
    mockJobsFetch();
    renderApp('/jobs');
    const section = (await screen.findByRole('heading', { name: 'Find your team' })).closest('section') as HTMLElement;
    await screen.findByRole('link', { name: /^Finance ?: 1 open role$/ });
    const result = await axe.run(section, { runOnly: ['label-content-name-mismatch'] });
    expect(result.violations.map((v) => `${v.id} (${v.nodes.length})`)).toEqual([]);
    // No aria-label at all: the name is built from what is on screen, so it cannot drift from it.
    for (const link of within(section).getAllByRole('link')) expect(link).not.toHaveAttribute('aria-label');
  });
});

describe('department images and gradients', () => {
  const SLUGS = [
    'engineering',
    'data-ai',
    'design',
    'people-hr',
    'sales',
    'customer-success',
    'finance',
    'marketing',
    'platform-security',
    'product',
  ];
  const IMAGE = ['engineering', 'data', 'design', 'hr', 'sales', 'support', 'finance', 'marketing', 'platform', 'product'];

  it('maps each of the ten departments to its own photo', () => {
    expect(SLUGS.map((s) => departmentVisual(s).image)).toEqual(IMAGE);
    expect(new Set(SLUGS.map((s) => departmentVisual(s).icon)).size).toBe(10);
    expect(DEPARTMENT_LOOKS).toHaveLength(10);
    SLUGS.forEach((s, i) => expect(departmentSources(s)?.src).toContain(`dept-${IMAGE[i]}`));
  });

  it('gives a department without a photo its own gradient and icon, never a repeated photo', () => {
    const a = departmentVisual('legal');
    const b = departmentVisual('facilities');
    expect(a.image).toBeNull();
    expect(departmentSources('legal')).toBeNull();
    expect(a.icon).toBe('building');
    expect(a.gradient).not.toBe(b.gradient);
    expect(DEPARTMENT_LOOKS.map((l) => l.gradient)).not.toContain(a.gradient);
  });
});

describe('About me projects', () => {
  beforeEach(() => {
    window.open = vi.fn() as unknown as typeof window.open;
  });

  it('shows TalentPath and Alankar only, with buttons that open in a new tab', () => {
    renderWith(<AboutMe />);
    const box = screen.getByTestId('about-me');
    expect(
      within(box)
        .getAllByRole('heading', { level: 4 })
        .map((h) => h.textContent),
    ).toEqual(['TalentPath', 'Alankar']);
    expect(box).not.toHaveTextContent('PulseLens');
    expect(box).not.toHaveTextContent('BI semantic layer');
    const visit = within(box).getByRole('link', { name: 'Visit site: TalentPath (opens in a new tab)' });
    expect(visit).toHaveAttribute('href', window.location.origin);
    expect(visit).toHaveAttribute('target', '_blank');
    expect(visit).toHaveAttribute('rel', 'noopener noreferrer');
    const code = within(box).getByRole('link', { name: 'View code: TalentPath (opens in a new tab)' });
    expect(code).toHaveAttribute('href', 'https://github.com/MarepalliAkhil/TalentPath');
    expect(within(box).getByRole('link', { name: 'View code: Alankar (opens in a new tab)' })).toHaveAttribute(
      'href',
      'https://github.com/MarepalliAkhil/Alankar',
    );
  });

  it('hides Visit site while the Alankar link is empty or still the placeholder', () => {
    expect(aboutJson.projects.find((p) => p.name === 'Alankar')?.siteUrl).toBe('');
    renderWith(<AboutMe />);
    expect(screen.queryByRole('link', { name: /Visit site: Alankar/ })).not.toBeInTheDocument();
    expect(projectUrl('')).toBe('');
    expect(projectUrl('PASTE_LINK_OR_LEAVE_EMPTY')).toBe('');
    expect(projectUrl('https://alankar.example.org')).toBe('https://alankar.example.org');
  });

  it('the whole card opens Visit site, or View code when there is no site', async () => {
    renderWith(<AboutMe />);
    await userEvent.click(screen.getByRole('heading', { level: 4, name: 'TalentPath' }));
    expect(window.open).toHaveBeenLastCalledWith(window.location.origin, '_blank', 'noopener,noreferrer');
    await userEvent.click(screen.getByRole('heading', { level: 4, name: 'Alankar' }));
    expect(window.open).toHaveBeenLastCalledWith('https://github.com/MarepalliAkhil/Alankar', '_blank', 'noopener,noreferrer');
    const calls = vi.mocked(window.open).mock.calls.length;
    await userEvent.click(screen.getByRole('link', { name: /View code: Alankar/ }));
    expect(vi.mocked(window.open).mock.calls.length).toBe(calls); // the link itself opens, the card does not double up
  });
});

describe('footer brand', () => {
  it('the footer call to action names the site, not an employer', async () => {
    mockJobsFetch();
    renderApp('/jobs');
    const cta = await screen.findByRole('region', { name: 'Your next step starts here' });
    expect(cta).toHaveTextContent('TalentPath careers');
    expect(cta).not.toHaveTextContent('Lumina');
  });
});
