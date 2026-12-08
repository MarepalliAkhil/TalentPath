import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { navFor } from '@/lib/nav';
import type { PayrollLine, PayrollOverview, PayrollRun } from '@/lib/payroll';
import type { PerformanceOverview, Review } from '@/lib/performance';
import { signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

/** Prompt 11: performance reviews, manager insights, the payroll approval order with anomaly flags and
 * the admin audit reports. HIRA drafts; people rate, approve and lock. */

// ---------------------------------------------------------------- helpers
type Value = unknown | ((body: unknown) => unknown);

/** fetch stub keyed by "METHOD /api/path" (or "/api/path"); passes JSON bodies parsed and FormData as is. */
function mockRoutes(routes: Record<string, Value>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
    const path = url.split('?')[0];
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = [`${method} ${path}`, path].find((k) => k in routes);
    if (!key)
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } });
    const raw = init?.body;
    const body = raw instanceof FormData ? raw : raw ? JSON.parse(String(raw)) : undefined;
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
const bodyOf = (mock: FetchMock, method: string, path: string, n = 0) => {
  const raw = (calls(mock, method, path)[n][1] as RequestInit).body;
  return raw instanceof FormData ? raw : JSON.parse(String(raw));
};

afterEach(() => {
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

const line: PayrollLine = {
  id: 'l1',
  employee: { id: 'e1', name: 'Asha Verma', code: 'LW1001', designation: 'Engineer' },
  month: '2026-10-01',
  pay_set: true,
  policy: { working_days_per_month: 22, hours_per_day: '8', overtime_enabled: false, overtime_multiplier: '1.00' },
  calendar_working_days: 21,
  worked_days: '19',
  paid_leave_days: '1',
  unpaid_leave_days: '0',
  holidays_days: '1',
  absent_days: '1',
  before_joining_days: '0',
  upcoming_days: '0',
  paid_days: '21',
  lop_days: '1',
  minutes_worked: 9120,
  hours_worked: '152:00',
  overtime_minutes: 0,
  approved_overtime_minutes: 0,
  monthly: 4_400_000,
  daily_rate: 200_000,
  hourly_rate: 25_000,
  lop: 200_000,
  overtime: 0,
  adjustment: 0,
  adjustment_reason: '',
  net: 4_200_000,
  corrections: [],
  corrections_total: 0,
  net_after_corrections: 4_200_000,
};

const run = (over: Partial<PayrollRun> = {}): PayrollRun => ({
  id: 'r1',
  month: '2026-10',
  month_label: 'October 2026',
  manager: 'Vikram Natarajan',
  status: 'submitted',
  status_label: 'Waiting for HR',
  finalised_by: null,
  finalised_at: null,
  month_ended: true,
  can_edit: false,
  can_submit: false,
  can_hr_decide: true,
  can_finalise: false,
  submitted_by: 'Vikram Natarajan',
  finalise_blocker: '',
  totals: { net: 4_200_000, lop_days: '1', paid_days: '21', minutes_worked: 9120 },
  lines: [line],
  flags: [
    {
      id: 'f1',
      run: 'r1',
      line: 'l1',
      code: 'adjustment_without_reason',
      label: 'Adjustment without a reason',
      message: 'Asha Verma: adjustment INR 2,500.00 has no reason.',
      status: 'open',
      status_label: 'Open',
      note: '',
      decided_by: null,
      decided_at: null,
    },
  ],
  ...over,
});

const emptyOverview: PayrollOverview = {
  month: '2026-10',
  month_label: 'October 2026',
  reviewer: false,
  scope: 'own',
  runs: [],
  team: [],
  corrections: [],
  can_decide_corrections: false,
  has_payslips: false,
};

describe('payroll approval order (Prompt 11)', () => {
  it('HR decides every anomaly flag before approving; the approval needs OK', async () => {
    setViewport(1280);
    let decided = false;
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/payroll': emptyOverview,
      'GET /api/payroll/payslips': { results: [] },
      'GET /api/payroll/review-queue': () => ({
        results: [
          run(decided ? { flags: [{ ...run().flags![0], status: 'resolved', status_label: 'Resolved', note: 'Reason added.' }] } : {}),
        ],
        labels: {},
      }),
      'POST /api/payroll/anomalies/f1/decide': () => {
        decided = true;
        return {};
      },
      'POST /api/payroll/runs/r1/hr-decision': run({
        status: 'approved',
        status_label: 'Approved by HR, waiting for admin',
        can_hr_decide: false,
      }),
    });
    renderApp('/payroll', 'hr');
    const flags = await screen.findByRole('list', { name: 'Anomaly flags, Vikram Natarajan, October 2026' });
    expect(within(flags).getByText(/has no reason/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve Vikram Natarajan, October 2026' })).toBeDisabled();
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(within(flags).getByRole('button', { name: 'Resolved' }));
    const ask = screen.getByRole('dialog', { name: 'Mark this flag resolved?' });
    await userEvent.type(within(ask).getByLabelText('What did you check?'), 'Reason added in the HR file.');
    await userEvent.click(within(ask).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/payroll/anomalies/f1/decide')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/payroll/anomalies/f1/decide')).toEqual({
      decision: 'resolved',
      note: 'Reason added in the HR file.',
      confirm: true,
    });
    const approve = await screen.findByRole('button', { name: 'Approve Vikram Natarajan, October 2026' });
    await waitFor(() => expect(approve).toBeEnabled());
    await userEvent.click(approve);
    const sure = screen.getByRole('dialog', { name: 'Approve October 2026 for Vikram Natarajan?' });
    expect(calls(fetchMock, 'POST', '/api/payroll/runs/r1/hr-decision')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/payroll/runs/r1/hr-decision')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/payroll/runs/r1/hr-decision')).toMatchObject({ decision: 'approve', confirm: true });
  });

  it('admin finalises and locks an HR-approved run after OK', async () => {
    setViewport(1280);
    const approved = run({
      status: 'approved',
      status_label: 'Approved by HR, waiting for admin',
      can_hr_decide: false,
      can_finalise: true,
      hr_approved_by: 'Anita Fernandes',
      flags: [],
    });
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/payroll': { ...emptyOverview, reviewer: true, scope: 'all', runs: [approved] },
      'GET /api/payroll/history': { months: [] },
      'GET /api/payroll/review-queue': { results: [approved], labels: {} },
      'POST /api/payroll/runs/r1/finalise': { ...approved, status: 'finalised', can_finalise: false },
    });
    renderApp('/payroll', 'admin');
    const card = await screen.findByRole('region', { name: 'Vikram Natarajan: October 2026' });
    expect(within(card).getByText(/Approved by Anita Fernandes \(HR\)/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Finalise and lock October 2026' }));
    const sure = screen.getByRole('dialog', { name: 'Finalise and lock October 2026 for 1 people?' });
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, finalise' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/payroll/runs/r1/finalise')).toHaveLength(1));
  });

  it('the payslip shows the performance bonus with its rule', async () => {
    setViewport(1280);
    mockRoutes({
      ...signedInApi,
      'GET /api/payroll/payslips/l1': {
        ...line,
        finalised: true,
        month_label: 'October 2026',
        employer: 'Lumina Works',
        bonus: 440_000,
        bonus_rule: { rating: 4, percent: 10, cycle: 'Q3 2026', eligible: true, capped: false, reason: '' },
        net: 4_640_000,
        net_after_corrections: 4_640_000,
        days: [],
      },
    });
    renderApp('/payroll/payslips/l1', 'employee');
    expect(await screen.findByText(/Performance bonus: rating 4 in Q3 2026, 10 % of monthly pay/)).toBeInTheDocument();
    expect(screen.getByText('INR 4,400.00')).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------- performance
const goal = {
  id: 'g1',
  employee: 'e1',
  cycle: 'c1',
  title: 'Ship the roadmap',
  measure: 'Items',
  target: '5 items',
  weight: 100,
  due_on: '2026-12-31',
  progress: 60,
  progress_note: '',
};
const cycle = {
  id: 'c1',
  name: 'Q4 2026',
  starts_on: '2026-10-01',
  ends_on: '2026-12-31',
  self_review_due: '2027-01-07',
  manager_review_due: '2027-01-14',
  status: 'open' as const,
};
const review = (over: Partial<Review> = {}): Review => ({
  id: 'rv1',
  cycle,
  employee: { id: 'e1', name: 'Asha Verma', code: 'LW1001', designation: 'Engineer' },
  status: 'manager_done',
  status_label: 'Waiting for HR',
  self_review: 'I shipped the roadmap items.',
  self_submitted_at: '2026-12-01T10:00:00Z',
  goals: [goal],
  weights_total: 100,
  can_self_review: false,
  can_manager_review: false,
  can_approve: false,
  manager_part: null,
  ...over,
});

describe('performance reviews (Prompt 11)', () => {
  it('the employee never sees a draft review', async () => {
    setViewport(390);
    mockRoutes({ ...signedInApi, 'GET /api/performance/reviews/rv1': review() });
    renderApp('/performance/reviews/rv1', 'employee');
    expect(await screen.findByText(/once HR has approved it/)).toBeInTheDocument();
    expect(screen.queryByText(/Overall rating/)).not.toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('HIRA drafts the comment; the manager rates and submits after OK', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/performance/reviews/rv1': review({ status: 'self_done', status_label: 'Self-review done', can_manager_review: true }),
      'PATCH /api/performance/reviews/rv1/manager': {},
      'POST /api/performance/reviews/rv1/draft-comment': {
        comment: 'Asha worked on 1 goal and reached 60 % of the target.',
        ai_generated: true,
        note: 'A draft for you to edit. HIRA does not rate: the ratings are yours.',
      },
      'POST /api/performance/reviews/rv1/manager': review(),
    });
    renderApp('/performance/reviews/rv1', 'manager');
    await userEvent.click(await screen.findByRole('button', { name: 'Draft the comment with HIRA' }));
    expect(await screen.findByText(/HIRA does not rate/)).toBeInTheDocument();
    expect((screen.getByLabelText('Comment for the employee') as HTMLTextAreaElement).value).toMatch(/60 % of the target/);
    expect((screen.getByLabelText('Overall rating') as HTMLSelectElement).value).toBe(''); // the draft never rates
    expect(screen.getByRole('button', { name: 'Submit to HR' })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText('Rating: Ship the roadmap'), '4');
    await userEvent.selectOptions(screen.getByLabelText('Overall rating'), '4');
    await userEvent.click(screen.getByRole('button', { name: 'Submit to HR' }));
    const sure = screen.getByRole('dialog', { name: 'Submit this review to HR?' });
    expect(calls(fetchMock, 'POST', '/api/performance/reviews/rv1/manager')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/performance/reviews/rv1/manager')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/performance/reviews/rv1/manager')).toMatchObject({
      ratings: { g1: { rating: '4' } },
      overall_rating: '4',
      confirm: true,
    });
  });

  it('lists my goals and my team, with HIRA goal drafts that save nothing', async () => {
    setViewport(1280);
    const overview: PerformanceOverview = {
      cycles: [cycle],
      cycle,
      mine: review({
        status: 'not_started',
        status_label: 'Not started',
        employee: { id: 'e0', name: 'Vikram Natarajan', code: 'LW1000', designation: 'Lead' },
      }),
      team: [
        {
          id: 'rv1',
          employee: { id: 'e1', name: 'Asha Verma' },
          cycle: 'Q4 2026',
          status: 'self_done',
          status_label: 'Self-review done',
          goals: 1,
          weights_total: 100,
          progress: 60,
        },
      ],
      hr_queue: [],
      is_hr: false,
    };
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/performance': overview,
      'POST /api/performance/goals/suggest': {
        drafts: [{ title: 'Improve release quality', measure: 'Reopened tickets', target: 'At most 2', weight: 30, due_on: '2026-12-31' }],
        ai_generated: false,
        note: 'Drafts only.',
      },
    });
    renderApp('/performance', 'manager');
    expect(await screen.findByRole('heading', { name: 'My goals' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Asha Verma' })).toHaveAttribute('href', '/performance/reviews/rv1');
    await userEvent.click(screen.getByRole('button', { name: 'Add goal for Asha Verma' }));
    const dialog = screen.getByRole('dialog', { name: 'Add a goal for Asha Verma' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Suggest SMART goals with HIRA' }));
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Use: Improve release quality' }));
    expect((within(dialog).getByLabelText(/^Goal/) as HTMLInputElement).value).toBe('Improve release quality');
    expect(calls(fetchMock, 'POST', '/api/performance/goals')).toHaveLength(0);
  });
});

// ---------------------------------------------------------------- manager insights and admin reports
describe('team insights and admin reports (Prompt 11)', () => {
  it('runs an approved report and shows workload numbers without labels', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/insights/pending': {
        leave: 2,
        regularisations: 1,
        payroll_to_submit: 1,
        reviews_to_write: 3,
        links: {
          leave: '/leave/approvals',
          regularisations: '/attendance',
          payroll_to_submit: '/payroll',
          reviews_to_write: '/performance',
        },
      },
      'GET /api/insights/reports': {
        results: [
          {
            id: 'overtime_trend',
            title: 'Overtime trend',
            explain: 'Time beyond the shift.',
            params: [{ name: 'months', label: 'Months', kind: 'int' }],
          },
        ],
      },
      'POST /api/insights/reports': {
        report: 'overtime_trend',
        title: 'Overtime trend',
        explain: '',
        params: { months: 3 },
        columns: ['Person', 'Oct 2026'],
        rows: [['Asha Verma', '12:30']],
        team_size: 1,
      },
      'GET /api/insights/workload': {
        results: [
          {
            employee: { id: 'e1', name: 'Asha Verma' },
            signals: [
              { code: 'overtime', label: 'Overtime', value: '12:30 / 2:00 / 0:00', usual_range: 'up to 10 h a month', outside: true },
              { code: 'long_days', label: 'Long days', value: '0', usual_range: '0 to 2 days in a row', outside: false },
              { code: 'leave_gap', label: 'Months since leave', value: '2', usual_range: 'up to 3 months', outside: false },
              { code: 'late_logouts', label: 'Late logouts', value: '1', usual_range: '0 to 4 days', outside: false },
            ],
          },
        ],
        note: 'Numbers with their usual range, never a judgement about a person.',
      },
    });
    renderApp('/team/insights', 'manager');
    expect(await screen.findByText('Reviews to write')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Report'), 'overtime_trend');
    await userEvent.type(screen.getByLabelText('Months'), '3');
    await userEvent.click(screen.getByRole('button', { name: 'Run report' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/insights/reports')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/insights/reports')).toEqual({ report: 'overtime_trend', params: { months: '3' } });
    expect(await screen.findByRole('region', { name: 'Overtime trend' })).toHaveTextContent('Asha Verma');
    const workload = await screen.findByRole('region', { name: 'Workload signals for my direct reports' });
    expect(workload).toHaveTextContent('above the usual up to 10 h a month');
    expect(document.body.textContent?.toLowerCase()).not.toMatch(/burnout|attrition/);
    expect(await axeViolations()).toEqual([]);
  });

  it('admin runs an audit template; the menu items follow the roles', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/admin/reports': { results: [{ id: 'failed_logins', title: 'Failed sign-ins', takes_days: true }] },
      'POST /api/admin/reports': {
        report: 'failed_logins',
        title: 'Failed sign-ins in the last 7 days',
        columns: ['Day', 'Kind', 'Email domain', 'Count'],
        rows: [['2026-12-07', 'failed', 'demo.example', 2]],
        count: 1,
      },
    });
    renderApp('/admin/reports', 'admin');
    await userEvent.selectOptions(await screen.findByLabelText('Report'), 'failed_logins');
    await userEvent.type(screen.getByLabelText('Days back'), '7');
    await userEvent.click(screen.getByRole('button', { name: 'Run report' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/admin/reports')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/admin/reports')).toEqual({ report: 'failed_logins', params: { days: '7' } });
    expect(await screen.findByRole('region', { name: 'Failed sign-ins in the last 7 days' })).toHaveTextContent('demo.example');
    expect(navFor('admin').map((i) => i.to)).toContain('/admin/reports');
    for (const role of ['hr', 'manager', 'employee', 'recruiter', 'candidate'] as const) {
      expect(navFor(role).map((i) => i.to)).not.toContain('/admin/reports');
    }
    expect(navFor('manager').map((i) => i.to)).toContain('/team/insights');
    expect(navFor('employee').map((i) => i.to)).not.toContain('/team/insights');
    expect(navFor('candidate').map((i) => i.to)).not.toContain('/performance');
  });
});
