import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { passwordScore } from '@/lib/password';
import { publicApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

/** Prompt 5: forgot password for every role, the reset page and its friendly bad-link page. */
type Reply = { status?: number; body: unknown };

function mockRoutes(routes: Record<string, Reply | ((body: unknown) => Reply)>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = [`${method} ${path}`, path].find((k) => k in routes);
    const json = (status: number, data: unknown) =>
      new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } });
    if (!key) return json(404, { detail: 'Not found' });
    const value = routes[key];
    const reply = typeof value === 'function' ? value(init?.body ? JSON.parse(String(init.body)) : undefined) : value;
    return json(reply.status ?? 200, reply.body);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}
const ok = (body: unknown = {}): Reply => ({ body });
const sent = (mock: ReturnType<typeof mockRoutes>, path: string) =>
  mock.mock.calls
    .filter(([input, init]) => String(input).split('?')[0] === path && (init as RequestInit | undefined)?.method === 'POST')
    .map(([, init]) => JSON.parse(String((init as RequestInit).body)));

const NEW = 'Brand-New-Pass-2026!';

describe('forgot password (Prompt 5)', () => {
  it('is linked from the login page', async () => {
    mockRoutes({ ...Object.fromEntries(Object.entries(publicApi).map(([k, v]) => [k, ok(v)])), '/api/auth/csrf': ok() });
    renderApp('/login');
    const link = await screen.findByRole('link', { name: /Forgot your password/ });
    expect(link).toHaveAttribute('href', '/forgot-password');
  });

  it('always shows the same message, whatever the email', async () => {
    const fetchMock = mockRoutes({
      '/api/auth/csrf': ok(),
      'POST /api/auth/password-reset': { status: 202, body: { detail: "If an account exists, we've emailed a reset link." } },
    });
    renderApp('/forgot-password');
    expect(screen.getByText(/works once, for 30 minutes/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Email/), 'nobody@mailbox.in');
    await userEvent.click(screen.getByRole('button', { name: 'Send reset link' }));
    expect(await screen.findByText(/If an account exists, we've emailed a reset link/)).toBeInTheDocument();
    expect(screen.queryByText(/nobody@mailbox.in/)).not.toBeInTheDocument();
    expect(sent(fetchMock, '/api/auth/password-reset')).toEqual([{ email: 'nobody@mailbox.in' }]);
  });
});

describe('reset password page (Prompt 5)', () => {
  it('rates the password and sends it with the link, then says other devices were signed out', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({
      '/api/auth/csrf': ok(),
      '/api/auth/password-reset/check': ok({ status: 'ok', detail: '' }),
      'POST /api/auth/password-reset/confirm': ok({ detail: 'Password updated. You can sign in now.' }),
    });
    renderApp('/reset-password?uid=abc&token=t0k3n');
    const field = await screen.findByLabelText(/^New password/);
    expect(screen.getByText(/not set yet/)).toBeInTheDocument();
    await userEvent.type(field, 'short');
    expect(screen.getByText('Too weak')).toBeInTheDocument();
    await userEvent.clear(field);
    await userEvent.type(field, NEW);
    expect(screen.getByText('Very strong')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Confirm new password/), NEW);
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Update password' }));
    expect(await screen.findByText(/Every other device was signed out/)).toBeInTheDocument();
    expect(sent(fetchMock, '/api/auth/password-reset/confirm')).toEqual([{ uid: 'abc', token: 't0k3n', password: NEW }]);
  });

  it('blocks passwords that break the rules before sending', async () => {
    const fetchMock = mockRoutes({ '/api/auth/csrf': ok(), '/api/auth/password-reset/check': ok({ status: 'ok' }) });
    renderApp('/reset-password?uid=abc&token=t0k3n');
    await userEvent.type(await screen.findByLabelText(/^New password/), '1234567890');
    await userEvent.type(screen.getByLabelText(/Confirm new password/), '1234567890');
    await userEvent.click(screen.getByRole('button', { name: 'Update password' }));
    expect(await screen.findByText('Do not use only numbers.')).toBeInTheDocument();
    expect(sent(fetchMock, '/api/auth/password-reset/confirm')).toEqual([]);
  });

  it.each([
    ['expired', /has expired/],
    ['used', /already been used/],
    ['invalid', /does not work/],
  ])('a %s link shows a friendly page with Send a new link', async (status, text) => {
    mockRoutes({ '/api/auth/csrf': ok(), '/api/auth/password-reset/check': ok({ status }) });
    renderApp('/reset-password?uid=abc&token=t0k3n');
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Send a new link' })).toHaveAttribute('href', '/forgot-password');
    expect(screen.queryByLabelText(/^New password/)).not.toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('a link that expires while the page is open still ends on the friendly page', async () => {
    mockRoutes({
      '/api/auth/csrf': ok(),
      '/api/auth/password-reset/check': ok({ status: 'ok' }),
      'POST /api/auth/password-reset/confirm': { status: 400, body: { detail: 'This link has expired.', code: 'expired' } },
    });
    renderApp('/reset-password?uid=abc&token=t0k3n');
    await userEvent.type(await screen.findByLabelText(/^New password/), NEW);
    await userEvent.type(screen.getByLabelText(/Confirm new password/), NEW);
    await userEvent.click(screen.getByRole('button', { name: 'Update password' }));
    const panel = await screen.findByText(/has expired/);
    expect(within(panel.closest('div')!.parentElement!).getByRole('link', { name: 'Send a new link' })).toBeInTheDocument();
  });

  it('a link without its parts is refused without asking the server', async () => {
    const fetchMock = mockRoutes({ '/api/auth/csrf': ok() });
    renderApp('/reset-password');
    expect(await screen.findByText(/does not work/)).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes('/password-reset/check'))).toEqual([]);
  });
});

describe('password strength score', () => {
  it('follows the rules: 10 characters and not only numbers', () => {
    expect(passwordScore('')).toBe(0);
    expect(passwordScore('short1!')).toBe(0);
    expect(passwordScore('12345678901234')).toBe(0);
    expect(passwordScore('abcdefghij')).toBe(1);
    expect(passwordScore(NEW)).toBe(4);
  });
});
