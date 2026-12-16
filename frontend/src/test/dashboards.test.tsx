import { useState, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '@/App';
import { AuthContext, type AuthValue } from '@/auth/AuthContext';
import type { DashboardData } from '@/lib/dashboard';
import { ROLES, type Role } from '@/lib/policy';
import type { User } from '@/lib/types';
import { page, signedInApi } from './fixtures';
import { axeViolations, fakeUser, renderApp, setViewport } from './utils';

/** D-164: every role's home is its dashboard; inline actions confirm first and roll back on error. */

const TITLES: Record<Role, string> = {
  candidate: 'My dashboard',
  recruiter: 'Hiring overview',
  manager: 'Team overview',
  employee: 'My workday',
  hr: 'HR overview',
  admin: 'Organisation overview',
};

const dash = (role: Role, over: Partial<DashboardData> = {}): DashboardData => ({
  role,
  today: '2026-12-11',
  kpis: [{ key: 'k1', label: 'Things waiting', value: 4, previous: 1, link: '' }],
  needs: [],
  charts: [
    {
      key: 'trend',
      title: 'A trend',
      summary: 'Numbers by month.',
      chart: { type: 'bar', x: 'month', series: [{ key: 'n', label: 'Count' }] },
      columns: [
        { key: 'month', label: 'Month' },
        { key: 'n', label: 'Count' },
      ],
      rows: [
        { month: 'Nov 2026', n: 3 },
        { month: 'Dec 2026', n: 5 },
      ],
      note: '',
    },
  ],
  recent: [{ id: 'r1', at: '2026-12-11T05:00:00Z', title: 'Something happened', link: '' }],
  extra: {},
  ...over,
});

type Reply = { status?: number; body: unknown };
const calls: { method: string; path: string; body: unknown }[] = [];

function mockFetch(routes: Record<string, unknown | ((body: unknown) => Reply)>) {
  calls.length = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path, body });
    const route = routes[`${method} ${path}`] ?? (method === 'GET' ? routes[path] : undefined);
    if (route === undefined)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const reply: Reply = typeof route === 'function' ? (route as (b: unknown) => Reply)(body) : { body: route };
    return new Response(JSON.stringify(reply.body), { status: reply.status ?? 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const baseApi = (role: Role, over: Partial<DashboardData> = {}) => ({
  ...signedInApi,
  '/api/dashboard/home': dash(role, over),
  '/api/applications': page([]),
  '/api/hira/briefing': {
    since: '2026-12-10T00:00:00Z',
    counts: {},
    needs_you_count: 0,
    needs_you: [],
    report: null,
    activity: '',
    message: 'While you were away, she had nothing new to report.',
    spoken: 'While you were away, she had nothing new to report.',
  },
  '/api/insights/workload': { results: [], note: 'Numbers with their usual range.' },
  '/api/leave/balances': { year: 2026, balances: [], types: [], hr_approval_over_days: 5 },
  '/api/payroll/payslips': { results: [] },
  '/api/attendance/me': {
    today: null,
    shift: { start: '09:30', end: '18:30', late_grace_minutes: 15, early_grace_minutes: 15, location: 'Hyderabad' },
    summary: { month: '2026-12', counts: {}, days: [] },
    regularisations: [],
  },
  '/api/demo/config': { demo_mode: false, demo_login: false, accounts: [] },
});

/** Auth that really signs in, so the landing after login can be followed to the dashboard. */
function signInApp(route: string, role: Role) {
  const user = fakeUser(role);
  function Provider({ children }: { children: ReactNode }) {
    const [current, setCurrent] = useState<User | null>(null);
    const value: AuthValue = {
      user: current,
      loading: false,
      signedOut: false,
      login: async () => {
        setCurrent(user);
        return user;
      },
      register: async () => {
        setCurrent(user);
        return user;
      },
      logout: async () => setCurrent(null),
    };
    return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
  }
  let path = '';
  function Where() {
    const loc = useLocation();
    path = loc.pathname + loc.search;
    return null;
  }
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Provider>
          <AppRoutes />
          <Where />
        </Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { where: () => path };
}

async function signIn() {
  await userEvent.type(screen.getByLabelText(/^Email/), 'someone@demo.example');
  await userEvent.type(screen.getByLabelText(/^Password/), 'Sturdy-Pass-2026');
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

beforeEach(() => {
  setViewport(1280);
  window.localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

describe('landing after sign-in', () => {
  it.each(ROLES)('%s lands on their own dashboard', async (role) => {
    mockFetch(baseApi(role));
    const app = signInApp('/login', role);
    await signIn();
    expect(await screen.findByRole('heading', { level: 1, name: TITLES[role] })).toBeInTheDocument();
    expect(app.where()).toBe(`/${role}`);
  });

  it('returns to a page the role may open (a deep link or an emailed link)', async () => {
    mockFetch({ ...baseApi('manager'), '/api/leave/approvals': { leave: [], regularisations: [], needs_attention: [] } });
    const app = signInApp('/login?next=%2Fleave%2Fapprovals', 'manager');
    await signIn();
    await waitFor(() => expect(app.where()).toBe('/leave/approvals'));
  });

  it('ignores a page the role may not open and goes to the dashboard', async () => {
    mockFetch(baseApi('candidate'));
    const app = signInApp('/login?next=%2Fadmin%2Faudit', 'candidate');
    await signIn();
    await waitFor(() => expect(app.where()).toBe('/candidate'));
  });

  it('never follows a link to another site', async () => {
    mockFetch(baseApi('recruiter'));
    const app = signInApp('/login?next=%2F%2Fevil.example%2Fsteal', 'recruiter');
    await signIn();
    await waitFor(() => expect(app.where()).toBe('/recruiter'));
  });

  it('registration lands on the candidate dashboard', async () => {
    mockFetch(baseApi('candidate'));
    const app = signInApp('/register', 'candidate');
    await userEvent.type(screen.getByLabelText(/^Full legal name/), 'Asha Verma');
    await userEvent.type(screen.getByLabelText(/^Email/), 'asha@example.test');
    await userEvent.type(screen.getByLabelText(/^Password/), 'Sturdy-Pass-2026');
    await userEvent.upload(screen.getByLabelText(/^Resume/), new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' }));
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'My dashboard' })).toBeInTheDocument();
    expect(app.where()).toBe('/candidate');
    expect(screen.getByText(/We filled in your profile from your resume/)).toBeInTheDocument();
  });

  it('/dashboard opens the dashboard of the role the person has now', async () => {
    mockFetch(baseApi('employee'));
    renderApp('/dashboard', 'employee');
    expect(await screen.findByRole('heading', { level: 1, name: 'My workday' })).toBeInTheDocument();
  });

  it('/dashboard asks a signed-out visitor to sign in first', async () => {
    mockFetch(baseApi('candidate'));
    renderApp('/dashboard', null);
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument();
  });
});

const applicant = {
  id: 'new_applicant:a1',
  kind: 'new_applicant',
  target: 'a1',
  title: 'Candidate #7F3A',
  detail: 'Applied to Backend Engineer',
  link: '/recruiter/jobs/j1/board',
  meta: { job: 'Backend Engineer' },
};

describe('Needs you', () => {
  it('asks "Are you sure?" first, then removes the item at once', async () => {
    let done = false;
    mockFetch({
      ...baseApi('recruiter'),
      '/api/dashboard/home': () => ({ body: dash('recruiter', { needs: done ? [] : [applicant] }) }),
      'POST /api/applications/a1/status': () => {
        done = true;
        return { body: { id: 'a1' } };
      },
    });
    renderApp('/recruiter', 'recruiter');
    const item = (await screen.findByText('Candidate #7F3A', { selector: 'p' })).closest('li') as HTMLElement;
    await userEvent.click(within(item).getByRole('button', { name: /^Shortlist/ }));
    const dialog = screen.getByRole('dialog', { name: 'Shortlist Candidate #7F3A?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(calls.some((c) => c.method === 'POST' && c.path.startsWith('/api/applications'))).toBe(false);

    await userEvent.click(within(item).getByRole('button', { name: /^Shortlist/ }));
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'Shortlist Candidate #7F3A?' })).getByRole('button', { name: 'OK, shortlist' }),
    );
    await waitFor(() => expect(screen.queryByText('Candidate #7F3A', { selector: 'p' })).not.toBeInTheDocument());
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/applications/a1/status');
    expect(post?.body).toEqual({ status: 'shortlisted', confirm: true });
    expect(await screen.findByText(/Done: shortlist for Candidate #7F3A/)).toBeInTheDocument();
  });

  it('a rejection needs a reason, and an error puts the item back', async () => {
    mockFetch({
      ...baseApi('recruiter', { needs: [applicant] }),
      'POST /api/applications/a1/status': () => ({ status: 400, body: { status: 'Someone else moved this card.' } }),
    });
    renderApp('/recruiter', 'recruiter');
    const item = (await screen.findByText('Candidate #7F3A', { selector: 'p' })).closest('li') as HTMLElement;
    await userEvent.click(within(item).getByRole('button', { name: /^Reject/ }));
    const dialog = screen.getByRole('dialog', { name: 'Reject Candidate #7F3A?' });
    const ok = within(dialog).getByRole('button', { name: 'OK, reject' });
    expect(ok).toBeDisabled();
    await userEvent.selectOptions(within(dialog).getByLabelText(/^Reason/), 'skills_gap');
    expect(ok).toBeEnabled();
    await userEvent.click(ok);
    expect(await screen.findByText(/did not go through: Someone else moved this card/)).toBeInTheDocument();
    expect(screen.getByText('Candidate #7F3A', { selector: 'p' })).toBeInTheDocument();
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/applications/a1/status')?.body).toEqual({
      status: 'rejected',
      reason: 'skills_gap',
      confirm: true,
    });
  });

  it('never shows a button the role is not allowed to use', async () => {
    // A hiring manager may open the board but may not move cards (applications.status is recruiter and HR only).
    mockFetch(baseApi('manager', { needs: [applicant] }));
    renderApp('/manager', 'manager');
    const item = (await screen.findByText('Candidate #7F3A', { selector: 'p' })).closest('li') as HTMLElement;
    expect(within(item).queryByRole('button', { name: /Shortlist|Reject/ })).not.toBeInTheDocument();
    expect(within(item).getByRole('link', { name: /^Open/ })).toHaveAttribute('href', '/recruiter/jobs/j1/board');
  });

  it('shows clash warnings on leave and approves through the existing endpoint', async () => {
    const leave = {
      id: 'leave:l1',
      kind: 'leave',
      target: 'l1',
      title: 'Ravi Kumar',
      detail: 'Casual leave, 1 day from 14 Dec',
      link: '/leave/approvals',
      meta: { warnings: ['Neha Gupta is also away on 14 Dec'] },
    };
    mockFetch({ ...baseApi('manager', { needs: [leave] }), 'POST /api/leave/requests/l1/approve': { id: 'l1' } });
    renderApp('/manager', 'manager');
    const item = (await screen.findByText('Ravi Kumar', { selector: 'p' })).closest('li') as HTMLElement;
    expect(within(item).getByText(/Neha Gupta is also away/)).toBeInTheDocument();
    await userEvent.click(within(item).getByRole('button', { name: /^Approve/ }));
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'Approve leave for Ravi Kumar?' })).getByRole('button', { name: 'OK, approve' }),
    );
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/leave/requests/l1/approve')).toBe(true));
  });

  it('an empty list says so with a next step', async () => {
    mockFetch(baseApi('hr'));
    renderApp('/hr', 'hr');
    expect(await screen.findByText("You're all caught up")).toBeInTheDocument();
  });
});

describe('dashboard states', () => {
  it('a failed load offers Try again', async () => {
    let fail = true;
    mockFetch({
      ...baseApi('admin'),
      '/api/dashboard/home': () => (fail ? { status: 500, body: { detail: 'Server error' } } : { body: dash('admin') }),
    });
    renderApp('/admin', 'admin');
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('We could not load your dashboard');
    fail = false;
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Things waiting')).toBeInTheDocument();
  });

  it('shows the change versus last week in words and the chart as a table on request', async () => {
    mockFetch(baseApi('recruiter'));
    renderApp('/recruiter', 'recruiter');
    expect(await screen.findByText('Up 3 on last week')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Table' }));
    expect(screen.getByRole('table', { name: 'A trend' })).toBeInTheDocument();
  });

  it("HIRA's briefing can be dismissed for today", async () => {
    mockFetch(baseApi('employee'));
    const first = renderApp('/employee', 'employee');
    const card = await screen.findByRole('region', { name: "HIRA's briefing" });
    await userEvent.click(within(card).getByRole('button', { name: 'Dismiss for today' }));
    expect(screen.queryByRole('region', { name: "HIRA's briefing" })).not.toBeInTheDocument();
    first.unmount();
    renderApp('/employee', 'employee');
    await screen.findByRole('heading', { level: 1, name: 'My workday' });
    expect(screen.queryByRole('region', { name: "HIRA's briefing" })).not.toBeInTheDocument();
  });

  it('quick actions list only pages the role may open', async () => {
    mockFetch(baseApi('manager'));
    renderApp('/manager', 'manager');
    const quick = (await screen.findByRole('heading', { name: 'Quick actions' })).closest('section') as HTMLElement;
    expect(within(quick).getByRole('link', { name: /Approvals/ })).toHaveAttribute('href', '/leave/approvals');
    expect(within(quick).queryByRole('link', { name: /Users and roles/ })).not.toBeInTheDocument();
  });

  it("a hiring manager reaches each assigned job's board and candidates from the dashboard (D-172)", async () => {
    const job = { id: 'j1', title: 'Platform Engineer', status: 'open', status_label: 'Open', applications: 3, new: 1 };
    mockFetch(baseApi('manager', { extra: { jobs: [job] } }));
    renderApp('/manager', 'manager');
    const table = await screen.findByRole('region', { name: 'Jobs assigned to you table' });
    expect(within(table).getByRole('link', { name: 'Board for Platform Engineer' })).toHaveAttribute('href', '/recruiter/jobs/j1/board');
    expect(within(table).getByRole('link', { name: 'Candidates for Platform Engineer' })).toBeInTheDocument();
    expect(within(table).queryByRole('link', { name: /Edit with JD writer/ })).not.toBeInTheDocument(); // recruiters edit
    expect(within(table).getByText('Open · 3 applicants · 1 new')).toBeInTheDocument(); // the phone summary line
  });

  it('a hiring manager with no assigned jobs is told how one appears', async () => {
    mockFetch(baseApi('manager', { extra: { jobs: [] } }));
    renderApp('/manager', 'manager');
    expect(await screen.findByText(/No published jobs are assigned to you yet/)).toBeInTheDocument();
  });
});

describe('accessibility', () => {
  it.each(ROLES)('the %s dashboard is axe clean', async (role) => {
    mockFetch(baseApi(role, { needs: role === 'recruiter' ? [applicant] : [] }));
    renderApp(`/${role}`, role);
    await screen.findByRole('heading', { level: 1, name: TITLES[role] });
    await screen.findByText('Things waiting');
    expect(await axeViolations()).toEqual([]);
  });
});
