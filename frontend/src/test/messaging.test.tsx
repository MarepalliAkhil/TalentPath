import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ConnectedDevices } from '@/components/ConnectedDevices';
import { Compose } from '@/components/messages/Messages';
import { signedInApi } from './fixtures';
import { axeViolations, renderApp, renderWith } from './utils';

/** D-175: Connected devices, messages and the email log's Retry. */
type Handler = (body: Record<string, unknown> | null) => unknown;

function route(routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; body: Record<string, unknown> | null }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const method = (init?.method ?? 'GET').toUpperCase();
    const path = url.split('?')[0];
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
    calls.push({ method, path, body });
    const hit = routes[`${method} ${path}`] ?? (method === 'GET' ? routes[path] : undefined);
    if (hit === undefined)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const data = typeof hit === 'function' ? (hit as Handler)(body) : hit;
    return new Response(JSON.stringify(data), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

const device = {
  id: 'd1',
  name: "Chrome on Akhil's laptop",
  prefix: 'tpx_abcd',
  scopes: ['notifications', 'actions', 'messages'],
  scope_labels: ['Read notifications', "Your role's quick actions", 'Messages'],
  created_at: '2026-12-10T10:00:00Z',
  expires_at: '2027-03-10T10:00:00Z',
  last_used_at: '2026-12-16T09:00:00Z',
  revoked_at: null,
  active: true,
};

describe('Connected devices', () => {
  it('shows a pairing code, lists devices with last use, and revokes only after asking', async () => {
    const calls = route({
      '/api/ext/devices': { results: [device], max_devices: 10 },
      'POST /api/ext/devices/pair-code': { code: '482913', expires_at: '2026-12-16T10:05:00Z', minutes: 5 },
      'POST /api/ext/devices/d1/revoke': { ...device, active: false, revoked_at: '2026-12-16T10:01:00Z' },
    });
    renderWith(
      <MemoryRouter>
        <main>
          <ConnectedDevices />
        </main>
      </MemoryRouter>,
    );
    const list = await screen.findByRole('list', { name: 'Connected devices' });
    expect(within(list).getByText("Chrome on Akhil's laptop")).toBeInTheDocument();
    expect(within(list).getByText(/last used/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Connect browser extension' }));
    expect(await screen.findByTestId('pair-code')).toHaveTextContent('482913');
    await userEvent.click(screen.getByRole('button', { name: "Revoke Chrome on Akhil's laptop" }));
    expect(calls.some((c) => c.path.endsWith('/revoke'))).toBe(false); // asks first
    await userEvent.click(screen.getByRole('button', { name: 'Revoke now' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/ext/devices/d1/revoke')?.body).toEqual({ confirm: true }));
    expect(await axeViolations()).toEqual([]);
  });

  it('is offered to staff on the profile but never to candidates', async () => {
    route({ ...signedInApi, '/api/profile': profile, '/api/ext/devices': { results: [], max_devices: 10 } });
    const staff = renderApp('/profile', 'hr');
    expect(await screen.findByRole('button', { name: 'Connect browser extension' })).toBeInTheDocument();
    expect(screen.getByText(/Interview invitations and offers are always sent/)).toBeInTheDocument();
    staff.unmount();
    route({ ...signedInApi, '/api/profile': profile });
    renderApp('/profile', 'candidate');
    await screen.findByText('Email notifications');
    expect(screen.queryByRole('button', { name: 'Connect browser extension' })).not.toBeInTheDocument();
  });
});

const profile = {
  id: 'u1',
  email: 'hr@demo.example',
  full_name: 'Divya Pillai',
  role: 'hr',
  role_label: 'HR',
  dashboard: '/hr',
  is_active: true,
  headline: '',
  location_text: 'Hyderabad',
  phone: '',
  address: '',
  linkedin_url: '',
  github_url: '',
  portfolio_url: '',
  skills: [],
  education: [],
  experience: [],
  date_of_birth: '1992-03-09',
  has_photo: false,
  employee: null,
  locked: { email: true, full_name: true, role: true, date_of_birth: true, employee_code: true, joined_on: true },
  notification_prefs: { messages: true },
  notification_categories: [{ key: 'messages', label: 'Messages from recruiters, HR and your manager' }],
  notification_note: 'Interview invitations and offers are always sent, even if their category is off.',
  resume_versions: [],
};

describe('messages', () => {
  it('drafts with HIRA into the box without sending, then sends only on Send', async () => {
    const onSent = vi.fn();
    const calls = route({
      '/api/messages/recipients': {
        results: [{ key: 'application:a1', type: 'candidate', label: 'Candidate 7F3A', detail: 'Candidate · Backend Engineer' }],
      },
      '/api/messages/templates': { results: [{ key: 'availability', label: 'Ask for availability' }] },
      'POST /api/messages/draft': {
        body: 'Hi [first name],\n\nCould you share two times?',
        ai_generated: false,
        template: 'availability',
        sent: false,
      },
      'POST /api/messages/threads': { id: 't1', messages: [] },
    });
    renderWith(
      <MemoryRouter>
        <Compose onSent={onSent} />
      </MemoryRouter>,
    );
    await userEvent.click(await screen.findByRole('button', { name: /Candidate 7F3A/ }));
    await userEvent.selectOptions(await screen.findByLabelText('Template'), 'availability');
    await userEvent.click(screen.getByRole('button', { name: 'Draft with HIRA' }));
    expect(await screen.findByLabelText('Message')).toHaveValue('Hi [first name],\n\nCould you share two times?');
    expect(screen.getByRole('status')).toHaveTextContent(/nothing is sent until you press Send/);
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/messages/threads')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(onSent).toHaveBeenCalled());
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/messages/threads')?.body).toEqual({
      to: 'application:a1',
      body: 'Hi [first name],\n\nCould you share two times?',
    });
    expect(await axeViolations()).toEqual([]);
  });

  it('shows a candidate their conversation with delivery status, and no staff templates', async () => {
    const thread = {
      id: 't1',
      kind: 'candidate',
      subject: 'Your application for Backend Engineer',
      with: 'Talent Acquisition Team, Northwind Analytics',
      job: { id: 'j1', title: 'Backend Engineer' },
      application_id: 'a1',
      reference: 'APP-2026-48213',
      last_message_at: '2026-12-16T09:00:00Z',
      preview: 'Hello',
      last_from: 'Meera Iyer, Talent Acquisition Team',
      unread: false,
      link: '/messages/t1',
    };
    const calls = route({
      ...signedInApi,
      '/api/messages/threads': { results: [thread], unread: 0, can_start: false },
      '/api/messages/threads/t1': {
        ...thread,
        reply_by_email: false,
        audit_view: false,
        can_reply: true,
        email_warning: '',
        messages: [
          {
            id: 'm1',
            author: 'Meera Iyer, Talent Acquisition Team',
            mine: false,
            body: 'Could you share two times?',
            channel: 'web',
            direction: 'outgoing',
            status: 'opened',
            status_label: 'Opened (approximate)',
            attachments: [],
            original: '',
            created_at: '2026-12-16T09:00:00Z',
          },
          {
            id: 'm2',
            author: 'You',
            mine: true,
            body: 'Tuesday works.',
            channel: 'email',
            direction: 'incoming',
            status: 'received',
            status_label: 'Received',
            attachments: [
              { name: 'cv.pdf', type: 'application/pdf', size: 20480, accepted: true, reason: '', url: '/api/messages/attachments/f1' },
            ],
            original: '',
            created_at: '2026-12-16T09:30:00Z',
          },
        ],
      },
    });
    renderApp('/messages/t1', 'candidate');
    const messages = await screen.findByRole('list', { name: 'Messages' });
    expect(within(messages).getByText('Could you share two times?')).toBeInTheDocument();
    expect(within(messages).getByText(/by email/)).toBeInTheDocument();
    expect(within(messages).getByRole('link', { name: 'cv.pdf' })).toHaveAttribute('href', '/api/messages/attachments/f1');
    expect(screen.queryByText('Show the original email')).not.toBeInTheDocument(); // staff only
    expect(screen.queryByRole('button', { name: 'New message' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Your reply')).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/messages/templates')).toBe(false);
    expect(await axeViolations()).toEqual([]);
  });
});

describe('email log', () => {
  it('retries a failed email after asking', async () => {
    const failed = {
      id: 'e1',
      to_email: 'x@test.example',
      kind: 'test_email',
      subject: 'Hello',
      body: 'x',
      status: 'failed',
      status_label: 'Failed',
      provider: 'smtp',
      attempts: 4,
      last_error: 'SMTP timeout',
      hold_reason: '',
      created_at: '2026-12-16T09:00:00Z',
      sent_at: null,
      attachment: null,
    };
    const calls = route({
      ...signedInApi,
      '/api/outbox': { count: 1, next: null, previous: null, results: [failed], provider: 'smtp', counts: { failed: 1 } },
      '/api/outbox/previews': { results: [] },
      'POST /api/outbox/e1/retry': { id: 'e1', status: 'sent' },
    });
    renderApp('/admin/outbox', 'admin');
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }));
    await userEvent.click(screen.getByRole('button', { name: 'Yes, retry' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/outbox/e1/retry')?.body).toEqual({ confirm: true }));
  });
});
