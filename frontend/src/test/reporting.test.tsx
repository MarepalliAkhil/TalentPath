import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AdminUser } from '@/lib/types';
import { page, signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

/** D-165: optional reporting managers assigned by admin, and role-based people pickers. */

type Reply = { status?: number; body: unknown };
const calls: { method: string; path: string; search: string; body: unknown }[] = [];

function mockFetch(routes: Record<string, unknown | ((body: unknown, search: string) => Reply)>) {
  calls.length = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const [path, search = ''] = url.split('?');
    const method = (init?.method ?? 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path, search, body });
    const route = routes[`${method} ${path}`] ?? (method === 'GET' ? routes[path] : undefined);
    if (route === undefined)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const reply: Reply = typeof route === 'function' ? (route as (b: unknown, s: string) => Reply)(body, search) : { body: route };
    return new Response(JSON.stringify(reply.body), { status: reply.status ?? 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
}

const person = (over: Partial<AdminUser> & { id: string; full_name: string }): AdminUser => ({
  email: `${over.id}@corp.test`,
  role: 'employee',
  role_label: 'Employee',
  dashboard: '/employee',
  is_active: true,
  lifecycle_status: 'employee',
  lifecycle_label: 'Employee',
  created_at: '2026-01-01T00:00:00Z',
  employee: {
    id: `e-${over.id}`,
    code: 'LW1001',
    designation: 'Engineer',
    department: 'Engineering',
    department_id: 'd1',
    location: 'Hyderabad',
    joined_on: '2025-01-01',
    manager: null,
    company: null,
  },
  status: 'active',
  status_label: 'Active',
  reporting: {
    manager: null,
    hr_contact: { id: 'hr1', name: 'Meera HR' },
    via: 'hr_contact',
    label: 'Unassigned, reports to HR: Meera HR',
  },
  can_have_manager: true,
  ...over,
});

const ravi = person({ id: 'u1', full_name: 'Ravi Kumar' });
const neha = person({
  id: 'u2',
  full_name: 'Neha Gupta',
  reporting: { manager: { id: 'em1', user_id: 'm1', name: 'Vikram Rao' }, hr_contact: null, via: 'manager', label: 'Vikram Rao' },
});
const vikram = person({
  id: 'm1',
  full_name: 'Vikram Rao',
  role: 'manager',
  role_label: 'Manager',
  reporting: { manager: null, hr_contact: null, via: 'hr', label: 'Unassigned, reports to HR' },
  can_have_manager: false,
});
const invited = person({ id: 'u3', full_name: 'Sana Invited', status: 'invite_pending', status_label: 'Invite pending' });

const managers = {
  results: [
    {
      id: 'm1',
      name: 'Vikram Rao',
      email: 'v@x',
      role: 'manager',
      role_label: 'Manager',
      department: { id: 'd1', name: 'Engineering' },
      status: 'active',
      selectable: true,
    },
    {
      id: 'm2',
      name: 'Kavya Reddy',
      email: 'k@x',
      role: 'manager',
      role_label: 'Manager',
      department: null,
      status: 'active',
      selectable: true,
    },
    {
      id: 'm3',
      name: 'Pending Manager',
      email: 'p@x',
      role: 'manager',
      role_label: 'Manager',
      department: null,
      status: 'invite_pending',
      selectable: false,
    },
  ],
};

const adminApi = (over: Record<string, unknown> = {}) => ({
  ...signedInApi,
  '/api/users': page([ravi, neha, vikram, invited]),
  '/api/people/picker': managers,
  '/api/people/settings': { default_hr_contact: null, unassigned_employees: 1 },
  '/api/departments': [{ id: 'd1', name: 'Engineering', slug: 'engineering' }],
  '/api/locations': [],
  '/api/companies': [],
  ...over,
});

beforeEach(() => setViewport(1280));
afterEach(() => vi.unstubAllGlobals());

describe('People page', () => {
  it('shows role, department, status and the reporting line, with no manager field on the invite form', async () => {
    mockFetch(adminApi());
    renderApp('/admin/staff', 'admin');
    const table = await screen.findByRole('table', { name: 'Accounts' });
    const raviRow = (await within(table).findByText('Ravi Kumar', { selector: 'td span.font-medium' })).closest('tr') as HTMLElement;
    expect(raviRow).toHaveTextContent('Engineering');
    expect(raviRow).toHaveTextContent('Unassigned, reports to HR: Meera HR');
    expect(within(raviRow).getByRole('button', { name: /^Assign/ })).toBeInTheDocument();
    const nehaRow = within(table).getByText('Neha Gupta', { selector: 'td span.font-medium' }).closest('tr') as HTMLElement;
    expect(within(nehaRow).getByRole('button', { name: /^Change/ })).toBeInTheDocument();
    expect(within(nehaRow).getByRole('button', { name: /^Remove/ })).toBeInTheDocument();
    const boss = within(table).getByText('Vikram Rao', { selector: 'td span.font-medium' }).closest('tr') as HTMLElement;
    expect(boss).toHaveTextContent('Managers report to nobody');
    expect(within(boss).queryByRole('button', { name: /^Assign|^Change/ })).not.toBeInTheDocument();
    expect(within(table).getByText('Sana Invited', { selector: 'td span.font-medium' }).closest('tr')).toHaveTextContent('Invite pending');
    const invite = screen.getByRole('heading', { name: 'Add a staff member' }).parentElement?.querySelector('form') as HTMLElement;
    expect(within(invite).queryByRole('combobox', { name: /Reporting manager/ })).not.toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('assigns after "Are you sure?", choosing only active managers', async () => {
    mockFetch(adminApi({ 'POST /api/people/reporting-manager': { changed: 1, results: [] } }));
    renderApp('/admin/staff', 'admin');
    const row = (await screen.findByText('Ravi Kumar', { selector: 'td span.font-medium' })).closest('tr') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: /^Assign/ }));
    const dialog = screen.getByRole('dialog', { name: 'Assign the reporting manager for Ravi Kumar?' });
    const ok = within(dialog).getByRole('button', { name: 'OK, assign' });
    expect(ok).toBeDisabled();
    const select = within(dialog).getByLabelText(/^Reporting manager/);
    await waitFor(() => expect(within(select).getByRole('option', { name: /Kavya Reddy/ })).toBeInTheDocument());
    expect(within(select).getByRole('option', { name: /Pending Manager \(Invite pending\)/ })).toBeDisabled();
    expect(
      calls.some((c) => c.path === '/api/people/picker' && c.search.includes('role=manager') && c.search.includes('department=d1')),
    ).toBe(true);
    await userEvent.selectOptions(select, 'm2');
    await userEvent.click(ok);
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST' && c.path === '/api/people/reporting-manager')?.body).toEqual({
        users: ['u1'],
        manager: 'm2',
        confirm: true,
      }),
    );
    expect(await screen.findByText(/Reporting manager saved for 1 person/)).toBeInTheDocument();
  });

  it('removes with a confirmation', async () => {
    mockFetch(adminApi({ 'POST /api/people/reporting-manager': { changed: 1, results: [] } }));
    renderApp('/admin/staff', 'admin');
    const row = (await screen.findByText('Neha Gupta', { selector: 'td span.font-medium' })).closest('tr') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: /^Remove/ }));
    const dialog = screen.getByRole('dialog', { name: "Remove Neha Gupta's reporting manager?" });
    expect(dialog).toHaveTextContent('stops reporting to Vikram Rao');
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/people/reporting-manager')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'OK, remove' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST' && c.path === '/api/people/reporting-manager')?.body).toEqual({
        users: ['u2'],
        manager: null,
        confirm: true,
      }),
    );
  });

  it('assigns many people at once', async () => {
    mockFetch(adminApi({ 'POST /api/people/reporting-manager': { changed: 2, results: [] } }));
    renderApp('/admin/staff', 'admin');
    await screen.findByText('Ravi Kumar', { selector: 'td span.font-medium' });
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select Ravi Kumar' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select Neha Gupta' }));
    expect(screen.queryByRole('checkbox', { name: 'Select Vikram Rao' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Assign reporting manager' }));
    const dialog = screen.getByRole('dialog', { name: 'Assign a reporting manager to 2 people?' });
    const select = within(dialog).getByLabelText(/^Reporting manager/);
    await waitFor(() => expect(within(select).getByRole('option', { name: /Kavya Reddy/ })).toBeInTheDocument());
    await userEvent.selectOptions(select, 'm2');
    await userEvent.click(within(dialog).getByRole('button', { name: 'OK, assign' }));
    await waitFor(() =>
      expect(
        (calls.find((c) => c.method === 'POST' && c.path === '/api/people/reporting-manager')?.body as { users: string[] }).users.sort(),
      ).toEqual(['u1', 'u2']),
    );
  });

  it('opens on the Unassigned filter from the dashboard link', async () => {
    mockFetch(adminApi());
    renderApp('/admin/staff?unassigned=1', 'admin');
    await screen.findByText('Ravi Kumar', { selector: 'td span.font-medium' });
    expect(calls.some((c) => c.path === '/api/users' && c.search.includes('unassigned=1'))).toBe(true);
    expect(screen.getByLabelText('Reporting manager')).toHaveValue('unassigned');
  });
});

describe('admin dashboard', () => {
  it('"N employees have no reporting manager" with the inline Assign', async () => {
    mockFetch(
      adminApi({
        '/api/dashboard/home': {
          role: 'admin',
          today: '2026-12-11',
          kpis: [],
          charts: [],
          recent: [],
          extra: {},
          needs: [
            {
              id: 'unassigned_employees:all',
              kind: 'unassigned_employees',
              target: 'all',
              title: '2 employees have no reporting manager',
              detail: 'Their requests go to HR.',
              link: '/admin/staff?unassigned=1',
              meta: {
                count: 2,
                employees: [
                  { id: 'u1', name: 'Ravi Kumar', department: 'Engineering', department_id: 'd1' },
                  { id: 'u4', name: 'Sameer Khan', department: 'Finance', department_id: 'd2' },
                ],
              },
            },
          ],
        },
        '/api/demo/config': { demo_mode: false, demo_login: false, accounts: [] },
        'POST /api/people/reporting-manager': { changed: 2, results: [] },
      }),
    );
    renderApp('/admin', 'admin');
    const item = (await screen.findByText('2 employees have no reporting manager', { selector: 'p' })).closest('li') as HTMLElement;
    await userEvent.click(within(item).getByRole('button', { name: /^Assign/ }));
    const dialog = screen.getByRole('dialog', { name: 'Assign a reporting manager to 2 people?' });
    expect(dialog).toHaveTextContent('Sameer Khan');
    const select = within(dialog).getByLabelText(/^Reporting manager/);
    await waitFor(() => expect(within(select).getByRole('option', { name: /Vikram Rao/ })).toBeInTheDocument());
    await userEvent.selectOptions(select, 'm1');
    await userEvent.click(within(dialog).getByRole('button', { name: 'OK, assign' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST' && c.path === '/api/people/reporting-manager')?.body).toEqual({
        users: ['u1', 'u4'],
        manager: 'm1',
        confirm: true,
      }),
    );
  });
});

describe('people pickers', () => {
  it('a newly accepted invite becomes selectable without reloading the page', async () => {
    let accepted = false;
    mockFetch(
      adminApi({
        '/api/people/picker': () => ({
          body: {
            results: [{ ...managers.results[2], status: accepted ? 'active' : 'invite_pending', selectable: accepted }],
          },
        }),
      }),
    );
    renderApp('/admin/staff', 'admin');
    const row = (await screen.findByText('Ravi Kumar', { selector: 'td span.font-medium' })).closest('tr') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: /^Assign/ }));
    const select = within(screen.getByRole('dialog')).getByLabelText(/^Reporting manager/);
    const option = await within(select).findByRole('option', { name: /Pending Manager/ });
    expect(option).toBeDisabled();
    accepted = true;
    window.dispatchEvent(new Event('focus'));
    // The picker refreshes on focus (and every 30 s): search typing also refetches straight away.
    await userEvent.type(within(screen.getByRole('dialog')).getByLabelText(/^Search reporting manager/), 'P');
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Pending Manager' })).toBeEnabled());
  });

  it('the job form offers recruiter, HR contact, hiring manager and interview panel by role', async () => {
    const people = (role: string) => [
      {
        id: `${role}-1`,
        name: `Active ${role}`,
        email: 'a@x',
        role,
        role_label: role,
        department: null,
        status: 'active',
        selectable: true,
      },
      {
        id: `${role}-2`,
        name: `Invited ${role}`,
        email: 'b@x',
        role,
        role_label: role,
        department: null,
        status: 'invite_pending',
        selectable: false,
      },
    ];
    mockFetch({
      ...signedInApi,
      '/api/departments': [{ id: 'd1', name: 'Engineering', slug: 'engineering' }],
      '/api/locations': [{ id: 'l1', name: 'Hyderabad', slug: 'hyderabad', country: 'India' }],
      '/api/job-levels': [{ id: 'v1', name: 'Senior', rank: 3 }],
      '/api/companies': [],
      '/api/people/picker': (_b: unknown, search: string) => {
        const role = new URLSearchParams(search).get('role') ?? '';
        return { body: { results: people(role) } };
      },
    });
    renderApp('/recruiter/jobs/new', 'recruiter');
    const hm = await screen.findByLabelText(/^Hiring manager/);
    await waitFor(() => expect(within(hm).getByRole('option', { name: 'Active manager' })).toBeInTheDocument());
    expect(within(hm).getByRole('option', { name: /Invited manager \(Invite pending\)/ })).toBeDisabled();
    const hr = screen.getByLabelText(/^HR contact/);
    await waitFor(() => expect(within(hr).getByRole('option', { name: 'Active hr' })).toBeInTheDocument());
    // A recruiter owns the jobs they post: the Recruiter field is shown but locked.
    expect(screen.getByLabelText(/^Recruiter$/)).toBeDisabled();
    const panel = screen.getByRole('group', { name: 'Interview panel' });
    await waitFor(() => expect(within(panel).getByRole('checkbox', { name: 'Active interviewer' })).toBeEnabled());
    expect(within(panel).getByRole('checkbox', { name: /Invited interviewer/ })).toBeDisabled();
  });

  it('HR posting a job is its HR contact by default and sees why someone is greyed out', async () => {
    const hrId = '00000000-0000-4000-8000-000000000002';
    mockFetch({
      ...signedInApi,
      '/api/departments': [{ id: 'd1', name: 'Engineering', slug: 'engineering' }],
      '/api/locations': [{ id: 'l1', name: 'Hyderabad', slug: 'hyderabad', country: 'India' }],
      '/api/job-levels': [{ id: 'v1', name: 'Senior', rank: 3 }],
      '/api/companies': [],
      '/api/people/picker': (_b: unknown, search: string) => {
        const role = new URLSearchParams(search).get('role') ?? '';
        const results =
          role === 'hr'
            ? [
                {
                  id: hrId,
                  name: 'Asha Verma',
                  email: 'hr@x',
                  role: 'hr',
                  role_label: 'HR',
                  department: null,
                  status: 'active',
                  selectable: true,
                },
                {
                  id: 'hr-new',
                  name: 'New HR',
                  email: 'n@x',
                  role: 'hr',
                  role_label: 'HR',
                  department: null,
                  status: 'invite_pending',
                  selectable: false,
                },
              ]
            : [];
        return { body: { results } };
      },
    });
    renderApp('/recruiter/jobs/new', 'hr');
    const hr = await screen.findByLabelText(/^HR contact/);
    await waitFor(() => expect(within(hr).getByRole('option', { name: 'Asha Verma' })).toBeInTheDocument());
    expect(hr).toHaveValue(hrId);
    expect(screen.getByText(/1 person has not accepted their invite yet/)).toBeInTheDocument();
    // HR may hand the job to a recruiter.
    expect(screen.getByLabelText(/^Recruiter$/)).toBeEnabled();
  });
});

describe('resend invite', () => {
  it('sends a new invite to a pending account after OK', async () => {
    mockFetch(adminApi({ 'POST /api/people/u3/resend-invite': { detail: 'A new invite was sent to u3@corp.test.' } }));
    renderApp('/admin/staff', 'admin');
    const row = (await screen.findByText('Sana Invited', { selector: 'td span.font-medium' })).closest('tr') as HTMLElement;
    // Only pending invites get the button.
    const raviRow = screen.getByText('Ravi Kumar', { selector: 'td span.font-medium' }).closest('tr') as HTMLElement;
    expect(within(raviRow).queryByRole('button', { name: /^Resend invite/ })).not.toBeInTheDocument();
    await userEvent.click(within(row).getByRole('button', { name: /^Resend invite/ }));
    const dialog = screen.getByRole('dialog', { name: 'Send Sana Invited a new invite?' });
    expect(calls.some((c) => c.path.endsWith('/resend-invite'))).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'OK, send' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/people/u3/resend-invite')?.body).toEqual({ confirm: true }));
    expect(await screen.findByText('A new invite was sent to u3@corp.test.')).toBeInTheDocument();
  });
});
