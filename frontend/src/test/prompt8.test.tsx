import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

/** Prompt 8: one HIRA chat for every role with streaming AI answers, confirmation cards, an "AI generated"
 * label, a basic-mode toggle and the consent notice; the admin's AI settings; consent in the profile. */

type Handler = unknown | ((body: unknown) => unknown);

function sse(events: unknown[]) {
  const text = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');
  return new Response(text, { status: 200, headers: { 'content-type': 'text/event-stream' } });
}

function mockRoutes(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = [`${method} ${path}`, path].find((k) => k in routes);
    if (!key)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const value = routes[key];
    const body = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : undefined;
    const data = typeof value === 'function' ? (value as (b: unknown) => unknown)(body) : value;
    if (data instanceof Response) return data;
    return new Response(JSON.stringify(data ?? {}), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function calls(mock: ReturnType<typeof mockRoutes>, method: string, path: string) {
  return mock.mock.calls.filter(
    ([input, init]) => String(input).split('?')[0] === path && ((init as RequestInit | undefined)?.method ?? 'GET') === method,
  );
}

const consent = {
  accepted: true,
  version: '2026-12-v1',
  accepted_at: '2026-12-07T10:00:00+05:30',
  notice: "HIRA uses an AI service. Don't share sensitive personal details.",
};
const status = { available: true, agents: ['employee', 'payroll'], consent };
const api = { ...signedInApi, '/api/auth/csrf': {}, '/api/employee/dashboard': {} };
const basicReply = {
  intent: 'leave_balance',
  answer: 'Available now: Casual leave: 11 days.',
  chips: [],
  jobs: [],
  applications: [],
  action: null,
  link: null,
  needs_sign_in: false,
};
const proposal = {
  id: 'p1',
  tool: 'propose_leave',
  summary: 'Apply casual leave on 2026-12-18 (1 day)?',
  status: 'pending',
  approval: 'Your manager approves it after you confirm.',
  expires_at: '2026-12-07T11:00:00+05:30',
  result: null,
};

async function openHira() {
  await userEvent.click(await screen.findByRole('button', { name: /Ask HIRA/ }));
  return screen.getByRole('dialog', { name: 'Ask HIRA' });
}

async function ask(panel: HTMLElement, text: string) {
  await userEvent.type(within(panel).getByLabelText('Your question'), text);
  await userEvent.click(within(panel).getByRole('button', { name: 'Send' }));
}

describe('HIRA with AI on', () => {
  beforeEach(() => {
    setViewport(1280);
    window.localStorage.clear();
  });

  it('streams the answer, labels it as AI generated and asks before changing anything', async () => {
    const fetchMock = mockRoutes({
      ...api,
      '/api/ai/status': status,
      'POST /api/ai/chat': () =>
        sse([
          { type: 'meta', agent: 'employee', ai: true },
          { type: 'proposal', proposal },
          { type: 'text', delta: 'I prepared this for you to confirm: ' },
          { type: 'text', delta: 'Apply casual leave on 2026-12-18 (1 day)?' },
          {
            type: 'done',
            answer: 'I prepared this for you to confirm: Apply casual leave on 2026-12-18 (1 day)?',
            agent: 'employee',
            outcome: 'ok',
            ai_generated: true,
            proposals: [proposal],
          },
        ]),
      'POST /api/ai/proposals/p1/confirm': { ...proposal, status: 'done', result: { summary: 'Sent for approval: 1 day.' } },
    });
    renderApp('/employee', 'employee');
    const panel = await openHira();
    expect(await within(panel).findByLabelText('Use basic mode')).not.toBeChecked();
    await ask(panel, 'Apply casual leave on the 18th');
    expect(await within(panel).findByText(/I prepared this for you to confirm: Apply casual leave/)).toBeInTheDocument();
    expect(within(panel).getByText(/AI generated/)).toBeInTheDocument();
    const chatCall = calls(fetchMock, 'POST', '/api/ai/chat')[0];
    expect((chatCall[1] as RequestInit).headers).toMatchObject({ Accept: 'text/event-stream' });
    expect(calls(fetchMock, 'POST', '/api/hira/ask')).toHaveLength(0);
    const card = within(panel).getByRole('group', { name: 'Needs your confirmation' });
    expect(within(card).getByText(/manager approves/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/ai/proposals/p1/confirm')).toHaveLength(1));
    expect(await within(panel).findAllByText('Sent for approval: 1 day.')).not.toHaveLength(0);
    expect(await axeViolations(panel)).toEqual([]);
  });

  it('falls back to the rule-based reply the server sends, with no AI label', async () => {
    mockRoutes({
      ...api,
      '/api/ai/status': status,
      'POST /api/ai/chat': () => sse([{ type: 'basic', reason: 'user_cap', reply: basicReply }]),
    });
    renderApp('/employee', 'employee');
    const panel = await openHira();
    await within(panel).findByLabelText('Use basic mode');
    await ask(panel, 'How many leaves do I have left?');
    expect(await within(panel).findByText('Available now: Casual leave: 11 days.')).toBeInTheDocument();
    expect(within(panel).queryByText(/AI generated/)).toBeNull();
  });

  it('uses basic mode when the person turns it on', async () => {
    const fetchMock = mockRoutes({ ...api, '/api/ai/status': status, 'POST /api/hira/ask': basicReply });
    renderApp('/employee', 'employee');
    const panel = await openHira();
    await userEvent.click(await within(panel).findByLabelText('Use basic mode'));
    await ask(panel, 'How many leaves do I have left?');
    expect(await within(panel).findByText('Available now: Casual leave: 11 days.')).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/ai/chat')).toHaveLength(0);
    expect(window.localStorage.getItem('hira-basic-mode')).toBe('1');
  });

  it('shows the consent notice first and records acceptance', async () => {
    const fetchMock = mockRoutes({
      ...api,
      '/api/ai/status': { ...status, consent: { ...consent, accepted: false, accepted_at: null } },
      'POST /api/ai/consent': consent,
    });
    renderApp('/candidate', 'candidate');
    const panel = await openHira();
    const notice = await within(panel).findByRole('region', { name: 'AI notice' });
    expect(notice).toHaveTextContent("HIRA uses an AI service. Don't share sensitive personal details.");
    expect(within(panel).getByRole('button', { name: 'Send' })).toBeDisabled();
    await userEvent.click(within(notice).getByRole('button', { name: 'I understand' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/ai/consent')).toHaveLength(1));
    await waitFor(() => expect(within(panel).queryByRole('region', { name: 'AI notice' })).toBeNull());
  });

  it('shows the notice again when the server says consent is needed', async () => {
    mockRoutes({
      ...api,
      '/api/ai/status': status,
      'POST /api/ai/chat': () =>
        new Response(JSON.stringify({ consent_required: true }), { status: 428, headers: { 'content-type': 'application/json' } }),
    });
    renderApp('/employee', 'employee');
    const panel = await openHira();
    await within(panel).findByLabelText('Use basic mode');
    await ask(panel, 'Hello');
    expect(await within(panel).findByRole('region', { name: 'AI notice' })).toBeInTheDocument();
  });
});

describe('HIRA with AI off', () => {
  it('looks and works exactly as before', async () => {
    const fetchMock = mockRoutes({
      ...api,
      '/api/ai/status': { available: false, agents: [], consent: { ...consent, accepted: false } },
      'POST /api/hira/ask': basicReply,
    });
    renderApp('/employee', 'employee');
    const panel = await openHira();
    await waitFor(() => expect(calls(fetchMock, 'GET', '/api/ai/status')).toHaveLength(1));
    expect(within(panel).queryByLabelText('Use basic mode')).toBeNull();
    expect(within(panel).queryByRole('region', { name: 'AI notice' })).toBeNull();
    await ask(panel, 'How many leaves do I have left?');
    expect(await within(panel).findByText('Available now: Casual leave: 11 days.')).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/ai/chat')).toHaveLength(0);
  });
});

const settings = {
  enabled: false,
  agents: { hiring: false, onboarding: false, employee: false, performance: false, payroll: false, admin: false },
  embeddings_enabled: false,
  per_user_daily_requests: 30,
  global_daily_requests: 500,
  monthly_budget_inr: '500.00',
  timeout_seconds: 20,
  retries: 1,
  breaker_failures: 3,
  breaker_cooldown_seconds: 300,
  max_tool_calls: 4,
  max_output_tokens: 700,
  memory_turns: 6,
  provider: 'fake',
  chat_model: 'fake-chat',
  embed_provider: 'fake',
  provider_key: 'set',
  budget_shutoff_month: '',
  updated_at: null,
};
const usage = {
  days: 30,
  turns: 3,
  by_outcome: { ok: 2, refused: 1 },
  by_agent: { employee: 3 },
  input_tokens: 420,
  output_tokens: 90,
  month_spend_inr: '0.00',
  breaker_open: false,
  recent: [
    {
      at: '2026-12-07T10:00:00+05:30',
      role: 'employee',
      agent: 'employee',
      outcome: 'ok',
      tools: ['leave_balance'],
      latency_ms: 12,
      cost_inr: '0.000000',
    },
  ],
};

describe('admin AI settings', () => {
  beforeEach(() => setViewport(1280));

  it('switches the AI on per agent, shows usage and never a key', async () => {
    const fetchMock = mockRoutes({
      ...api,
      'GET /api/ai/settings': settings,
      'PUT /api/ai/settings': (body: unknown) => ({ ...settings, ...(body as object) }),
      '/api/ai/usage': usage,
    });
    const { container } = renderApp('/admin/ai', 'admin');
    expect(await screen.findByRole('heading', { level: 1, name: 'HIRA AI settings' })).toBeInTheDocument();
    expect(await screen.findByText(/key set/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/Use the AI service for HIRA/));
    await userEvent.click(screen.getByLabelText(/Employee self-service/));
    await userEvent.click(screen.getByRole('button', { name: 'Save AI settings' }));
    await waitFor(() => expect(calls(fetchMock, 'PUT', '/api/ai/settings')).toHaveLength(1));
    const sent = JSON.parse(String((calls(fetchMock, 'PUT', '/api/ai/settings')[0][1] as RequestInit).body));
    expect(sent.enabled).toBe(true);
    expect(sent.agents.employee).toBe(true);
    expect(sent.agents.hiring).toBe(false);
    expect(await screen.findByText(/Saved. The change is in the audit log./)).toBeInTheDocument();
    expect(screen.getByRole('table')).toHaveTextContent('leave_balance');
    expect(document.title).toContain('HIRA AI settings');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('is only in the admin menu', async () => {
    mockRoutes({ ...api, 'GET /api/ai/settings': settings, '/api/ai/usage': usage });
    renderApp('/admin', 'admin');
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'HIRA AI' })).toHaveAttribute('href', '/admin/ai');
  });
});

describe('profile: AI consent', () => {
  it('shows when the person accepted and lets them withdraw and clear memory', async () => {
    const fetchMock = mockRoutes({
      ...api,
      '/api/ai/status': status,
      'DELETE /api/ai/consent': { ...consent, accepted: false, accepted_at: null },
      'DELETE /api/ai/memory': { messages: 0 },
      '/api/profile': {
        id: 'u1',
        email: 'employee@demo.example',
        full_name: 'Asha Verma',
        role: 'employee',
        role_label: 'Employee',
        dashboard: '/employee',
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
        date_of_birth: null,
        has_photo: false,
        employee: null,
        locked: { email: true, full_name: true, role: true, date_of_birth: true, employee_code: true, joined_on: true },
        notification_prefs: {},
        notification_categories: [],
        resume_versions: [],
      },
    });
    renderApp('/profile', 'employee');
    const card = (await screen.findByRole('heading', { name: 'HIRA and AI' })).closest('section') as HTMLElement;
    expect(card).toHaveTextContent('notice 2026-12-v1');
    await userEvent.click(within(card).getByRole('button', { name: 'Clear HIRA memory' }));
    await waitFor(() => expect(calls(fetchMock, 'DELETE', '/api/ai/memory')).toHaveLength(1));
    await userEvent.click(within(card).getByRole('button', { name: 'Withdraw consent' }));
    await waitFor(() => expect(calls(fetchMock, 'DELETE', '/api/ai/consent')).toHaveLength(1));
    expect(await within(card).findByText(/You have not accepted the AI notice/)).toBeInTheDocument();
  });
});
