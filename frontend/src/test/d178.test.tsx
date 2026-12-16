import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { EmailTimeline } from '@/components/EmailActivity';
import { page, signedInApi } from './fixtures';
import { axeViolations, renderApp, renderWith } from './utils';

/** D-178: email activity, sourcing leads, quiet hours on the bell and the profile, and the admin audit view. */
type Handler = (body: Record<string, unknown> | null, search: string) => unknown;

function route(routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; search: string; body: Record<string, unknown> | null }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const method = (init?.method ?? 'GET').toUpperCase();
    const [path, search = ''] = url.split('?');
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
    calls.push({ method, path, search, body });
    const hit = routes[`${method} ${path}`] ?? (method === 'GET' ? routes[path] : undefined);
    if (hit === undefined)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const data = typeof hit === 'function' ? (hit as Handler)(body, search) : hit;
    return new Response(JSON.stringify(data), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

const OPENED_NOTE = 'Opens are approximate: some mail apps open every email automatically. TalentPath never decides anything from it.';

describe('email activity timeline', () => {
  it('shows each step with its time and explains that opens are approximate', async () => {
    renderWith(
      <main>
        <EmailTimeline
          steps={[
            { event: 'sent', label: 'Sent', at: '2026-12-16T09:00:00Z' },
            { event: 'delivered', label: 'Delivered', at: '2026-12-16T09:00:05Z' },
            { event: 'opened', label: 'Opened (approximate)', at: '2026-12-16T09:30:00Z', note: OPENED_NOTE },
            { event: 'hard_bounce', label: 'Bounced', at: '2026-12-16T09:31:00Z' },
          ]}
        />
      </main>,
    );
    const list = screen.getByRole('list', { name: 'Email activity' });
    expect(
      within(list)
        .getAllByRole('listitem')
        .map((li) => li.textContent?.split(' · ')[0].replace('→', '').trim()),
    ).toEqual(['Sent', 'Delivered', 'Opened (approximate)', 'Bounced']);
    const why = screen.getByRole('button', { name: 'Why approximate?' });
    expect(why).toHaveAccessibleDescription(OPENED_NOTE);
    expect(screen.getByRole('tooltip', { hidden: true })).toHaveTextContent(/never decides anything/);
    expect(await axeViolations()).toEqual([]);
  });
});

const lead = {
  id: 'l1',
  url: 'https://example.com/in/asha',
  title: 'Asha R. profile',
  note: 'Strong Django work',
  status: 'new',
  status_label: 'New',
  job: { id: 'j1', title: 'Backend Engineer' },
  saved_by: 'Meera Iyer',
  invited_at: null,
  created_at: '2026-12-16T09:00:00Z',
};
const statuses = [
  { value: 'new', label: 'New' },
  { value: 'contacted', label: 'Contacted' },
  { value: 'applied', label: 'Applied' },
  { value: 'not_a_fit', label: 'Not a fit' },
];

describe('sourcing leads', () => {
  it('changes a status and invites to apply only after a confirmation step', async () => {
    const calls = route({
      ...signedInApi,
      '/api/ext/leads': { results: [lead], jobs: [{ id: 'j1', title: 'Backend Engineer' }], statuses },
      'PATCH /api/ext/leads/l1': { ...lead, status: 'contacted', status_label: 'Contacted' },
      'POST /api/ext/leads/l1/invite': { ...lead, status: 'contacted', invited_at: '2026-12-16T10:00:00Z' },
    });
    renderApp('/recruiter/leads', 'recruiter');
    const list = await screen.findByRole('list', { name: 'Sourcing leads' });
    expect(within(list).getByRole('link', { name: /Asha R. profile/ })).toHaveAttribute('rel', 'noopener noreferrer nofollow');
    expect(within(list).getByText(/For Backend Engineer/)).toBeInTheDocument();
    await userEvent.selectOptions(within(list).getByLabelText('Status'), 'contacted');
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ status: 'contacted' }));
    await userEvent.type(within(list).getByLabelText('Their email address'), 'asha@example.com');
    await userEvent.click(within(list).getByRole('button', { name: 'Invite to apply' }));
    expect(calls.some((c) => c.path.endsWith('/invite'))).toBe(false); // asks first
    await userEvent.click(within(list).getByRole('button', { name: 'Send invitation for Backend Engineer' }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/api/ext/leads/l1/invite')?.body).toEqual({ email: 'asha@example.com', confirm: true }),
    );
    expect(await screen.findByText('Invitation sent with the job link.')).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('filters by job and is in HR navigation too', async () => {
    const calls = route({
      ...signedInApi,
      '/api/ext/leads': { results: [], jobs: [{ id: 'j1', title: 'Backend Engineer' }], statuses },
    });
    renderApp('/recruiter/leads', 'hr');
    await userEvent.selectOptions(await screen.findByLabelText('Show job'), 'none');
    await waitFor(() => expect(calls.some((c) => c.path === '/api/ext/leads' && c.search === 'job=none')).toBe(true));
    expect(await screen.findByText('No leads match')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Sourcing leads' }).length).toBeGreaterThan(0);
  });
});

describe('quiet hours', () => {
  it('lets the person show held notifications now', async () => {
    const calls = route({
      ...signedInApi,
      '/api/notifications': { ...page([]), unread_count: 0, held_count: 3 },
      'POST /api/notifications/release': { released: 3 },
    });
    renderApp('/notifications', 'recruiter');
    expect(await screen.findByText(/3 notifications are waiting for your quiet hours to end/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Show now' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/notifications/release')).toBe(true));
  });

  it('edits quiet hours, the Morning summary time and the time zone on the profile', async () => {
    const quiet = {
      quiet_enabled: true,
      quiet_start: '21:00',
      quiet_end: '08:00',
      digest_time: '08:30',
      time_zone: 'Asia/Kolkata',
      desktop_types: { applications: true },
      type_labels: { applications: 'New applications and stage changes' },
      essential_note: 'Interviews within 24 hours, interview invitations, offers and offer deadlines are never held back.',
    };
    const profile = {
      id: 'u1',
      email: 'c@demo.example',
      full_name: 'Asha Rao',
      role: 'candidate',
      role_label: 'Candidate',
      dashboard: '/candidate',
      is_active: true,
      headline: '',
      location_text: '',
      phone: '',
      address: '',
      linkedin_url: '',
      github_url: '',
      portfolio_url: '',
      skills: [],
      education: [],
      experience: [],
      date_of_birth: null,
      has_photo: false,
      employee: null,
      locked: { email: true, full_name: true, role: true, date_of_birth: false, employee_code: false, joined_on: false },
      notification_prefs: {},
      notification_categories: [],
      resume_versions: [],
      quiet_hours: quiet,
    };
    const calls = route({
      ...signedInApi,
      '/api/profile': profile,
      'PUT /api/profile/notifications': ((body: Record<string, unknown> | null) => ({
        ...profile,
        quiet_hours: { ...quiet, ...(body?.quiet as object) },
      })) as Handler,
    });
    renderApp('/profile', 'candidate');
    const start = await screen.findByLabelText('Quiet from');
    expect(start).toHaveValue('21:00');
    expect(screen.getByText(/never held back/)).toBeInTheDocument();
    await userEvent.clear(start);
    await userEvent.type(start, '22:00');
    await userEvent.selectOptions(screen.getByLabelText('Time zone'), 'Europe/London');
    await userEvent.click(screen.getByRole('button', { name: 'Save quiet hours' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/profile/notifications')?.body).toEqual({
        quiet: { quiet_enabled: true, quiet_start: '22:00', quiet_end: '08:00', digest_time: '08:30', time_zone: 'Europe/London' },
      }),
    );
  });
});

describe('admin audit view of messages', () => {
  it('reads a conversation without a reply box and shows a bounced-address warning', async () => {
    const thread = {
      id: 't9',
      kind: 'candidate',
      subject: 'Your application for Backend Engineer',
      with: 'Asha Rao',
      job: { id: 'j1', title: 'Backend Engineer' },
      application_id: 'a1',
      reference: 'APP-2026-10001',
      last_message_at: '2026-12-16T09:00:00Z',
      preview: 'Hello',
      last_from: 'Meera Iyer',
      unread: false,
      link: '/messages/t9',
    };
    route({
      ...signedInApi,
      '/api/messages/threads': ((_body: unknown, search: string) =>
        search.includes('audit=1')
          ? { results: [thread], unread: 0, can_start: true, audit: true }
          : { results: [], unread: 0, can_start: true, audit: true }) as Handler,
      '/api/messages/threads/t9': {
        ...thread,
        reply_by_email: true,
        audit_view: true,
        can_reply: false,
        email_warning: 'Their email address bounced: they will not get emails.',
        messages: [
          {
            id: 'm1',
            author: 'Asha Rao',
            mine: false,
            body: 'Tuesday works.',
            channel: 'email',
            direction: 'incoming',
            status: 'received',
            status_label: 'Received',
            attachments: [],
            original: 'Tuesday works.\n\nOn Mon, Meera wrote:\n> Hello',
            created_at: '2026-12-16T09:00:00Z',
          },
        ],
      },
    });
    renderApp('/messages/t9', 'admin');
    await userEvent.click(await screen.findByLabelText('Audit view: every conversation (read only)'));
    expect(await screen.findByText(/you are not part of it, so you cannot reply/)).toBeInTheDocument();
    expect(screen.getByText(/bounced/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Your reply')).not.toBeInTheDocument();
    await userEvent.click(screen.getByText('Show the original email'));
    expect(screen.getByText(/Meera wrote/)).toBeInTheDocument();
  });
});
