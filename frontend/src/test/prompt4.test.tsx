import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { brand } from '@/lib/brand';
import { TOURS } from '@/lib/tours';
import { publicApi, signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

type Value = unknown | ((body: unknown) => unknown);

function mockRoutes(routes: Record<string, Value>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = [`${method} ${path}`, path].find((k) => k in routes);
    if (!key)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const value = routes[key];
    const data = typeof value === 'function' ? (value as (b: unknown) => unknown)(body) : value;
    return new Response(JSON.stringify(data ?? {}), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}
type FetchMock = ReturnType<typeof mockRoutes>;
const calls = (mock: FetchMock, method: string, path: string) =>
  mock.mock.calls.filter(
    ([input, init]) => String(input).split('?')[0] === path && ((init as RequestInit | undefined)?.method ?? 'GET') === method,
  );
const bodies = (mock: FetchMock, method: string, path: string) =>
  calls(mock, method, path).map(([, init]) => JSON.parse(String((init as RequestInit).body)));

afterEach(() => {
  window.sessionStorage.clear();
});

const demoOn = {
  demo_mode: true,
  accounts: ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'].map((role) => ({ role, label: role })),
};

// A blocklist of real hiring and HR product companies: none may appear on the page or in its meta tags.
const REAL_COMPANIES = ['Phenom', 'TurboHire', 'Darwinbox', 'Keka', 'Workday', 'Naukri', 'LinkedIn Talent', 'Greenhouse', 'Lever'];
const SECTIONS = [
  'Overview',
  'The journey',
  'HIRA for every role',
  'Hiring features',
  'HR, onboarding and payroll',
  'Architecture',
  'Quality evidence',
  'Security and privacy',
  'Honest limits',
  'Try it',
  'About me',
  'Contact',
];

/** Puts text in a field in one paste, so a slow machine does not time out typing it key by key. */
async function fill(field: HTMLElement, text: string) {
  await userEvent.click(field);
  await userEvent.paste(text);
}

describe('For recruiters page (Prompt 4, A)', () => {
  it('names no real company, has every section in order with a menu, one h1 and is axe clean', async () => {
    setViewport(1280);
    mockRoutes({ ...publicApi, '/api/demo/config': demoOn });
    renderApp('/for-recruiters');
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    const text = `${document.body.textContent} ${document.head.innerHTML} ${document.title}`;
    for (const name of REAL_COMPANIES) expect(text).not.toContain(name);
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(SECTIONS);
    const menu = screen.getByRole('navigation', { name: 'On this page' });
    expect(
      within(menu)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(SECTIONS);
    expect(within(menu).getByRole('link', { name: 'Contact' })).toHaveAttribute('href', '#contact');
    expect(screen.getByRole('link', { name: brand.author.email })).toHaveAttribute('href', `mailto:${brand.author.email}`);
    const hrefs = (name: RegExp) => screen.getAllByRole('link', { name }).map((a) => a.getAttribute('href'));
    expect(hrefs(/GitHub/)).toContain(brand.author.github);
    expect(hrefs(/LinkedIn/)).toContain(brand.author.linkedin);
    expect(screen.getByRole('list', { name: 'The flow, step by step' }).children.length).toBeGreaterThanOrEqual(10);
    expect((await screen.findAllByRole('button', { name: /Try as/i })).length).toBeGreaterThan(0);
    expect(await axeViolations()).toEqual([]);
  });

  it('demo buttons exist only on this page and the sign-in page (D-186)', async () => {
    for (const path of ['/', '/jobs', '/register']) {
      mockRoutes({ ...publicApi, '/api/demo/config': demoOn });
      const view = renderApp(path);
      await screen.findAllByRole('heading', { level: 1 });
      await waitFor(() => expect(screen.queryByRole('button', { name: /Try as/i })).not.toBeInTheDocument());
      view.unmount();
    }
  });

  it('the contact form sends name, email and message with the anti-spam fields', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({
      ...publicApi,
      '/api/auth/csrf': {},
      'POST /api/contact': { detail: 'Thank you. Your message is on its way.' },
    });
    renderApp('/for-recruiters');
    const form = screen.getByRole('form', { name: 'Contact form' });
    await fill(within(form).getByLabelText(/Your name/), 'Riya Sen');
    await fill(within(form).getByLabelText(/Your email/), 'riya@example.org');
    await fill(within(form).getByLabelText(/Message/), 'I liked the payroll flow; can we talk?');
    await userEvent.click(within(form).getByRole('button', { name: 'Send message' }));
    expect(await screen.findByText('Thank you. Your message is on its way.')).toBeInTheDocument();
    const [body] = bodies(fetchMock, 'POST', '/api/contact');
    expect(body).toMatchObject({ name: 'Riya Sen', email: 'riya@example.org', website: '' });
    expect(Number(body.started_at)).toBeLessThanOrEqual(Date.now());
    expect(await axeViolations()).toEqual([]);
  }, 15_000);

  it('shows the rate-limit message from the server', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/contact'))
        return new Response(JSON.stringify({ detail: 'Request was throttled.' }), {
          status: 429,
          headers: { 'content-type': 'application/json' },
        });
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    });
    vi.stubGlobal('fetch', fetchMock);
    renderApp('/for-recruiters');
    const form = screen.getByRole('form', { name: 'Contact form' });
    await fill(within(form).getByLabelText(/Your name/), 'Riya Sen');
    await fill(within(form).getByLabelText(/Your email/), 'riya@example.org');
    await fill(within(form).getByLabelText(/Message/), 'I liked the payroll flow; can we talk?');
    await userEvent.click(within(form).getByRole('button', { name: 'Send message' }));
    expect(await within(form).findByRole('alert')).toHaveTextContent(/throttled|Too many/);
  });
});

// ---------------------------------------------------------------- B. the tour
describe('HIRA tour guide (Prompt 4, B)', () => {
  it('has one tour per role with 5 to 9 steps, ending at For recruiters (UI Part 3)', () => {
    for (const role of ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin']) {
      expect(TOURS[role].length, role).toBeGreaterThanOrEqual(5);
      expect(TOURS[role].length, role).toBeLessThanOrEqual(9);
      expect(TOURS[role].at(-1)?.title, role).toBe('For recruiters');
    }
  });

  it('offers the tour on a first sign-in, steps with Next and Back, and Skip is stored on the server', async () => {
    setViewport(1280);
    let state = { role: 'employee', status: '', step: 0, offer: true };
    const fetchMock = mockRoutes({
      ...signedInApi,
      '/api/auth/csrf': {},
      'GET /api/tour': () => state,
      'POST /api/tour': (body: unknown) => {
        const b = body as { action: string; step: number };
        state = { ...state, status: b.action === 'skip' ? 'skipped' : 'completed', step: b.step, offer: false };
        return state;
      },
    });
    renderApp('/employee', 'employee');
    const welcome = await screen.findByRole('dialog', { name: 'Welcome' }, { timeout: 3000 });
    expect(await within(welcome).findByText(/Want a quick tour/)).toBeInTheDocument();
    await userEvent.click(within(welcome).getByRole('button', { name: 'Start the tour' }));
    const first = await screen.findByRole('dialog', { name: TOURS.employee[0].title });
    expect(within(first).getByText(`Step 1 of ${TOURS.employee.length}`)).toBeInTheDocument();
    expect(within(first).getByRole('button', { name: 'Back' })).toBeDisabled();
    expect(document.activeElement).toBe(first); // focus moves to the card
    await userEvent.click(within(first).getByRole('button', { name: 'Next' }));
    const second = await screen.findByRole('dialog', { name: TOURS.employee[1].title });
    await userEvent.click(within(second).getByRole('button', { name: 'Back' }));
    await screen.findByRole('dialog', { name: TOURS.employee[0].title });
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Skip tour' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/tour')).toHaveLength(1));
    expect(bodies(fetchMock, 'POST', '/api/tour')[0]).toEqual({ action: 'skip', step: 0 });
    expect(screen.queryByRole('dialog', { name: TOURS.employee[0].title })).not.toBeInTheDocument();
  });

  it('is not offered again once seen, and the profile menu starts it again', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({
      ...signedInApi,
      '/api/auth/csrf': {},
      'GET /api/tour': { role: 'manager', status: 'completed', step: 6, offer: false },
      'POST /api/tour': (body: unknown) => ({
        role: 'manager',
        status: '',
        step: 0,
        offer: (body as { action: string }).action === 'restart',
      }),
    });
    renderApp('/manager', 'manager');
    await screen.findByRole('heading', { level: 1 });
    await new Promise((r) => setTimeout(r, 600));
    expect(screen.queryByRole('dialog', { name: 'Welcome' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Account menu/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Take the tour again' }));
    const step = await screen.findByRole('dialog', { name: TOURS.manager[0].title });
    // On a phone the menu is closed, so the card says where to look; it sits as a bottom sheet.
    expect(await within(step).findByText(/Open the menu at the top left/)).toBeInTheDocument();
    expect(step.className).toContain('inset-x-0');
    expect(bodies(fetchMock, 'POST', '/api/tour')[0]).toEqual({ action: 'restart' });
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog', { name: TOURS.manager[0].title })).not.toBeInTheDocument());
  });
});

// ---------------------------------------------------------------- C. corporate design
describe('corporate design (Prompt 4, C)', () => {
  it('one left sidebar layout for every role and a text logo when no logo file exists', async () => {
    setViewport(1280);
    for (const role of ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'] as const) {
      mockRoutes({ ...signedInApi });
      const view = renderApp(`/${role}`, role);
      const nav = await screen.findByRole('navigation', { name: 'Main' });
      expect(nav.closest('aside')).not.toBeNull();
      expect(screen.getAllByText(brand.name).length).toBeGreaterThan(0);
      view.unmount();
    }
  });

  it('the logo opens the TalentPath home page from every role portal', async () => {
    setViewport(1280);
    for (const role of ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'] as const) {
      mockRoutes({ ...signedInApi });
      const view = renderApp(`/${role}`, role);
      const nav = await screen.findByRole('navigation', { name: 'Main' });
      const logo = nav.closest('aside')!.querySelector('a[title="TalentPath home page"]');
      expect(logo, role).not.toBeNull();
      expect(logo).toHaveAttribute('href', '/');
      view.unmount();
    }
  });

  it('loading shows a skeleton with a spoken label, not a spinner', async () => {
    mockRoutes({ ...signedInApi, '/api/payroll': () => new Promise(() => undefined) });
    renderApp('/payroll', 'employee');
    await waitFor(() => expect(document.querySelector('[role="status"] .skeleton')).not.toBeNull());
    const status = document.querySelector('[role="status"] .skeleton')!.closest('[role="status"]')!;
    expect(status).toHaveTextContent('Loading');
    expect(document.querySelector('.animate-spin')).toBeNull();
  });
});
