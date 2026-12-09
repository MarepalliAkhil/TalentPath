import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AboutMe, about } from '@/components/AboutMe';
import aboutJson from '@shared/about-me.json';
import { publicApi } from './fixtures';
import { axeViolations, renderApp, renderWith } from './utils';

/** D-161: one-click demo sign-in from For recruiters, and the About me section built from shared/about-me.json. */

const ROLES = ['candidate', 'recruiter', 'manager', 'employee', 'hr', 'admin'];
const LABEL: Record<string, string> = { hr: 'HR' };
const demo = (over: Record<string, unknown> = {}) => ({
  demo_mode: true,
  demo_login: true,
  accounts: ROLES.map((role) => ({ role, label: role[0].toUpperCase() + role.slice(1), ready: true })),
  upload_limit_bytes: 1048576,
  ...over,
});
const DASH: Record<string, string> = {
  candidate: '/candidate',
  recruiter: '/recruiter',
  manager: '/manager',
  employee: '/employee',
  hr: '/hr',
  admin: '/admin',
};

type Reply = { status?: number; body: unknown };
function mockFetch(routes: Record<string, Reply | ((body: unknown) => Reply)>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = [`${method} ${path}`, path].find((k) => k in routes);
    const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : undefined;
    const route = key ? routes[key] : { status: 404, body: { detail: 'Not found' } };
    const reply = typeof route === 'function' ? route(body) : route;
    return new Response(JSON.stringify(reply.body), { status: reply.status ?? 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}
const base = Object.fromEntries(Object.entries(publicApi).map(([k, v]) => [k, { body: v }]));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Try it buttons on For recruiters', () => {
  it.each(ROLES)('signs in as %s, from signed out and from signed in, and posts the role only', async (role) => {
    for (const signedInAs of [null, 'admin'] as const) {
      const fetchMock = mockFetch({
        ...base,
        '/api/demo/config': { body: demo() },
        'POST /api/auth/demo-login': (body) => ({
          body: {
            user: {
              id: 'demo',
              email: `${role}@demo.example`,
              full_name: 'Demo',
              role,
              role_label: role,
              dashboard: DASH[role],
              is_active: true,
            },
            sent: body,
          },
        }),
      });
      const view = renderApp('/for-recruiters', signedInAs);
      const name = `Try as ${LABEL[role] ?? role}`;
      await userEvent.click(await screen.findByRole('button', { name }));
      await waitFor(() =>
        expect(fetchMock.mock.calls.filter(([u, i]) => String(u).includes('/api/auth/demo-login') && i?.method === 'POST')).toHaveLength(1),
      );
      const [, init] = fetchMock.mock.calls.find(([u]) => String(u).includes('/api/auth/demo-login'))!;
      expect(JSON.parse(String(init!.body))).toEqual({ role });
      view.unmount();
    }
  });

  it('is hidden, never an error, when one-click demo sign-in is off', async () => {
    mockFetch({ ...base, '/api/demo/config': { body: demo({ demo_login: false, accounts: [] }) } });
    renderApp('/for-recruiters');
    await screen.findByText(/One-click demo sign-in is switched off/);
    expect(screen.queryByRole('button', { name: /^Try as/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/not allowed/)).not.toBeInTheDocument();
  });

  it('shows a friendly message when the demo accounts are missing', async () => {
    mockFetch({
      ...base,
      '/api/demo/config': { body: demo() },
      'POST /api/auth/demo-login': { status: 409, body: { detail: 'missing', code: 'demo_accounts_missing' } },
    });
    renderApp('/for-recruiters');
    await userEvent.click(await screen.findByRole('button', { name: 'Try as HR' }));
    expect(await screen.findByText(/demo accounts are being set up/)).toBeInTheDocument();
    expect(screen.queryByText(/not allowed/)).not.toBeInTheDocument();
  });

  it('warns before clicking when the server says the accounts are not ready', async () => {
    mockFetch({
      ...base,
      '/api/demo/config': { body: demo({ accounts: ROLES.map((role) => ({ role, label: role, ready: false })) }) },
    });
    renderApp('/for-recruiters');
    expect(await screen.findByText(/demo accounts are being set up/)).toBeInTheDocument();
  });
});

describe('About me', () => {
  it('renders every part from shared/about-me.json', () => {
    renderWith(<AboutMe />);
    const box = screen.getByTestId('about-me');
    expect(about).toEqual(expect.objectContaining({ name: aboutJson.name }));
    expect(within(box).getByRole('heading', { name: 'Akhil Marepalli' })).toBeInTheDocument();
    expect(box).toHaveTextContent('B.Tech CSE student (2027) · Full-stack and AI-assisted software builder');
    expect(box).toHaveTextContent('Vijayawada, Andhra Pradesh · open to Hyderabad and remote');
    expect(box).toHaveTextContent(aboutJson.intro);
    expect(box).toHaveTextContent(aboutJson.howIWork);
    for (const item of aboutJson.whatIBring) expect(box.textContent).toContain(item.split(': ')[1]);
    for (const skill of aboutJson.skills) expect(within(box).getByText(skill, { selector: '.skill-chip' })).toBeInTheDocument();
    for (const name of ['TalentPath', 'Alankar', 'PulseLens', 'BI semantic layer']) {
      expect(within(box).getByRole('heading', { level: 4, name })).toBeInTheDocument();
    }
    expect(box).toHaveTextContent(aboutJson.certifications);
    expect(box).toHaveTextContent(aboutJson.lookingFor);
    expect(within(box).getByRole('link', { name: /Code on GitHub for TalentPath/ })).toHaveAttribute(
      'href',
      'https://github.com/MarepalliAkhil/TalentPath',
    );
    expect(within(box).getByRole('link', { name: /Contact me/ })).toHaveAttribute('href', '#contact');
    expect(within(box).getByRole('link', { name: /^GitHub/ })).toHaveAttribute('href', 'https://github.com/MarepalliAkhil');
    expect(within(box).getByRole('link', { name: /^LinkedIn/ })).toBeInTheDocument();
    expect(within(box).getByRole('link', { name: 'Email' })).toHaveAttribute('href', expect.stringMatching(/^mailto:/));
  });

  it('shows initials without a photo and hides Download resume without a file', () => {
    renderWith(<AboutMe photo="" resume="" />);
    expect(screen.getByTestId('about-initials')).toHaveTextContent('AM');
    expect(screen.queryByRole('link', { name: /Download resume/ })).not.toBeInTheDocument();
  });

  it('shows the photo and the resume button when the files exist', () => {
    renderWith(<AboutMe photo="/brand/me.webp" resume="/brand/resume.pdf" />);
    expect(screen.getByRole('img', { name: 'Photo of Akhil Marepalli' })).toHaveAttribute('src', '/brand/me.webp');
    expect(screen.getByRole('link', { name: /Download resume/ })).toHaveAttribute('href', '/brand/resume.pdf');
  });

  it('names no hiring product company and has no axe violations', async () => {
    const { container } = renderWith(<AboutMe />);
    for (const name of ['Phenom', 'TurboHire', 'Darwinbox', 'Keka', 'Workday', 'Naukri', 'Greenhouse', 'Zenoti']) {
      expect(container.textContent).not.toContain(name);
    }
    expect(await axeViolations(container)).toEqual([]);
  });
});
