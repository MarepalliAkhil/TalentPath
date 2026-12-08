import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { PayrollLine, PayrollOverview, WorkTime } from '@/lib/payroll';
import { rupees } from '@/lib/payroll';
import type { HiraBriefing } from '@/lib/types';
import { englishVoices, isFemaleVoice, pickVoice, voiceKey, type VoiceLike } from '@/lib/voice';
import { signedInApi } from './fixtures';
import { axeViolations, fakeUser, renderApp, setViewport } from './utils';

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
const bodyOf = (mock: FetchMock, method: string, path: string) => JSON.parse(String((calls(mock, method, path)[0][1] as RequestInit).body));

afterEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
});

// ---------------------------------------------------------------- C. the female voice
const v = (name: string, lang: string): VoiceLike => ({ name, lang });
const RAVI = v('Microsoft Ravi - English (India)', 'en-IN');
const HEERA = v('Microsoft Heera - English (India)', 'en-IN');
const ZIRA = v('Microsoft Zira - English (United States)', 'en-US');
const DAVID = v('Microsoft David - English (United States)', 'en-US');
const GOOGLE_F = v('Google UK English Female', 'en-GB');
const GOOGLE_M = v('Google UK English Male', 'en-GB');
const HINDI = v('Google हिन्दी', 'hi-IN');

describe('HIRA voice selection (Prompt 3, C)', () => {
  it('prefers a female en-IN voice, then a female English voice, then en-IN, then English, then the default', () => {
    expect(pickVoice([RAVI, ZIRA, HEERA, DAVID])).toEqual({ voice: HEERA, reason: 'female-en-IN' });
    expect(pickVoice([RAVI, DAVID, ZIRA])).toEqual({ voice: ZIRA, reason: 'female-en' });
    expect(pickVoice([DAVID, RAVI, HINDI])).toEqual({ voice: RAVI, reason: 'en-IN' });
    expect(pickVoice([HINDI, GOOGLE_M])).toEqual({ voice: GOOGLE_M, reason: 'en' });
    expect(pickVoice([HINDI])).toEqual({ voice: null, reason: 'default' });
    expect(pickVoice([])).toEqual({ voice: null, reason: 'default' });
  });

  it('a saved choice wins, and a saved voice missing on this device falls back', () => {
    expect(pickVoice([HEERA, DAVID], DAVID.name)).toEqual({ voice: DAVID, reason: 'saved' });
    expect(pickVoice([HEERA, DAVID], 'Voice from another laptop').reason).toBe('female-en-IN');
  });

  it('reads gender from the name: "Female" is not mistaken for "Male", and known names count', () => {
    expect(isFemaleVoice(GOOGLE_F)).toBe(true);
    expect(isFemaleVoice(GOOGLE_M)).toBe(false);
    for (const name of ['Veena', 'Samantha', 'Microsoft Zira Desktop', 'Heera']) expect(isFemaleVoice(v(name, 'en-US'))).toBe(true);
    expect(isFemaleVoice(DAVID)).toBe(false);
    expect(englishVoices([DAVID, HINDI, ZIRA, RAVI, HEERA]).map((x) => x.name)).toEqual([HEERA.name, ZIRA.name, RAVI.name, DAVID.name]);
  });
});

const managerBriefing: HiraBriefing = {
  since: '2026-11-20T10:00:00Z',
  counts: {},
  needs_you_count: 0,
  needs_you: [],
  report: {
    role: 'manager',
    title: 'Your team report',
    items: [
      { key: 'present', label: 'Team members present today', count: 3, link: '/worktime' },
      { key: 'on_leave', label: 'On leave today', count: 1, link: '/team-calendar' },
    ],
    text: 'HIRA here. She checked your team work. Team members present today: 3. On leave today: 1.',
  },
  activity: '',
  message: 'HIRA here. She checked your team work. Team members present today: 3. On leave today: 1.',
  spoken: 'HIRA here. She checked your team work. Team members present today: 3. On leave today: 1.',
};

describe('HIRA briefing voice controls (Prompt 3, C)', () => {
  it('plays in her female voice, pauses and resumes, and remembers the chosen voice per user', async () => {
    setViewport(1280);
    const synth = window.speechSynthesis as unknown as Record<string, ReturnType<typeof vi.fn>>;
    synth.getVoices.mockReturnValue([DAVID, RAVI, HEERA, ZIRA]);
    synth.speak.mockClear();
    mockRoutes({ ...signedInApi, '/api/auth/csrf': {}, 'GET /api/hira/briefing': managerBriefing, 'POST /api/hira/briefing': {} });
    renderApp('/manager', 'manager');
    const dialog = await screen.findByRole('dialog', { name: 'HIRA briefing' });
    expect(within(dialog).getByTestId('hira-message')).toHaveTextContent(managerBriefing.message); // full text always visible
    const picker = within(dialog).getByLabelText('Her voice');
    expect(picker).toHaveValue(HEERA.name);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Play spoken briefing' }));
    const utterance = synth.speak.mock.calls[0][0] as { text: string; voice: VoiceLike; lang: string };
    expect(utterance.voice.name).toBe(HEERA.name);
    expect(utterance.lang).toBe('en-IN');
    expect(utterance.text).toBe(managerBriefing.spoken);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Pause' }));
    expect(synth.pause).toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole('button', { name: /Resume/ }));
    expect(synth.resume).toHaveBeenCalled();
    await userEvent.selectOptions(picker, ZIRA.name);
    expect(window.localStorage.getItem(voiceKey(fakeUser('manager').id))).toBe(ZIRA.name);
    await userEvent.click(within(dialog).getByRole('button', { name: /Mute voice/ }));
    expect(within(dialog).getByRole('button', { name: 'Play spoken briefing' })).toBeDisabled();
    expect(await axeViolations()).toEqual([]);
    synth.getVoices.mockReturnValue([]);
  });
});

// ---------------------------------------------------------------- A. work time
const workTime: WorkTime = {
  from: '2026-11-19',
  to: '2026-11-25',
  scope: 'team',
  people: [
    { id: 'e1', name: 'Asha Verma', code: 'LW1001' },
    { id: 'e2', name: 'Rahul Verma', code: 'LW1002' },
  ],
  departments: [{ id: 'd1', name: 'Engineering' }],
  statuses: [
    { value: 'present', label: 'Present' },
    { value: 'late', label: 'Late' },
  ],
  totals: { rows: 2, present: 1, absent: 1, on_leave: 0, late: 1, early: 0, hours: '8:40' },
  rows: [
    {
      date: '2026-11-25',
      employee: 'e1',
      name: 'Asha Verma',
      code: 'LW1001',
      department: 'Engineering',
      status: 'present',
      status_label: 'Present',
      holiday: '',
      first_login: '09:41',
      last_logout: '18:40',
      check_in: '09:50',
      check_out: '18:30',
      hours: '8:40',
      minutes: 520,
      hours_from: 'attendance',
      late: true,
      early: false,
      on_leave: false,
      half_day_leave: false,
      missing_checkout: false,
    },
    {
      date: '2026-11-25',
      employee: 'e2',
      name: 'Rahul Verma',
      code: 'LW1002',
      department: 'Engineering',
      status: 'absent',
      status_label: 'Absent',
      holiday: '',
      first_login: null,
      last_logout: null,
      check_in: null,
      check_out: null,
      hours: '0:00',
      minutes: 0,
      hours_from: '',
      late: false,
      early: false,
      on_leave: false,
      half_day_leave: false,
      missing_checkout: false,
    },
  ],
  truncated: false,
};

describe('work time page (Prompt 3, A)', () => {
  it('shows first login, last logout, check-in, check-out, hours and flags, with filters and CSV', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({ ...signedInApi, 'GET /api/worktime': workTime });
    renderApp('/worktime', 'manager');
    expect(await screen.findByRole('heading', { level: 1, name: 'Work time' })).toBeInTheDocument();
    const table = await screen.findByRole('table');
    const asha = within(table)
      .getByRole('rowheader', { name: /Asha Verma/ })
      .closest('tr') as HTMLElement;
    for (const text of ['09:41', '18:40', '09:50', '18:30', '8:40', 'Late']) expect(within(asha).getByText(text)).toBeInTheDocument();
    expect(screen.getByText(/No location is ever recorded/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'late');
    await waitFor(() => expect(calls(fetchMock, 'GET', '/api/worktime').some(([u]) => String(u).includes('status=late'))).toBe(true));
    expect(screen.getByRole('link', { name: 'Download CSV' }).getAttribute('href')).toMatch(/^\/api\/worktime\.csv\?.*status=late/);
    expect(await axeViolations()).toEqual([]);
  });
});

// ---------------------------------------------------------------- B. payroll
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

const overview: PayrollOverview = {
  month: '2026-10',
  month_label: 'October 2026',
  reviewer: true,
  scope: 'team',
  runs: [
    {
      id: 'r1',
      month: '2026-10',
      month_label: 'October 2026',
      manager: 'Vikram Natarajan',
      status: 'draft',
      status_label: 'Draft',
      finalised_by: null,
      finalised_at: null,
      month_ended: true,
      can_edit: true,
      can_submit: true,
      can_finalise: false,
      finalise_blocker: '',
      totals: { net: 4_200_000, lop_days: '1', paid_days: '21', minutes_worked: 9120 },
      lines: [line],
    },
  ],
  team: [
    {
      id: 'e9',
      name: 'Ishaan Malhotra',
      code: 'LW1031',
      designation: 'Frontend Engineer',
      joined_on: '2026-11-20',
      manager: 'Vikram Natarajan',
      pay: { set: false, monthly_in_hand: null, monthly_text: '', set_at: null },
    },
  ],
  corrections: [],
  can_decide_corrections: false,
  has_payslips: true,
};

const history = {
  months: [{ month: '2026-10', label: 'Oct 2026', status: 'draft', people: 1, cost: 4_200_000, paid_days: 21, lop_days: 1, hours: 152 }],
};

describe('payroll for managers (Prompt 3, B)', () => {
  it('shows the rates before saving a new joiner’s pay, and saves only after OK', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      '/api/auth/csrf': {},
      'GET /api/payroll': overview,
      'GET /api/payroll/history': history,
      'POST /api/payroll/pay/e9/preview': {
        monthly_in_hand: 6_600_000,
        monthly_text: 'INR 66,000.00',
        daily_rate: 300_000,
        hourly_rate: 37_500,
        daily_text: 'INR 3,000.00',
        hourly_text: 'INR 375.00',
        policy: line.policy,
        explanation: 'INR 66,000.00 / (22 working days x 8 hours)',
      },
      'PUT /api/payroll/pay/e9': {},
    });
    renderApp('/payroll', 'manager');
    await userEvent.click(await screen.findByRole('button', { name: 'Enter pay for Ishaan Malhotra' }));
    const dialog = screen.getByRole('dialog', { name: 'Monthly in-hand pay: Ishaan Malhotra' });
    await userEvent.type(within(dialog).getByLabelText(/Monthly in-hand pay/), '66000');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Show the rates' }));
    expect(await within(dialog).findByText('INR 375.00')).toBeInTheDocument();
    expect(within(dialog).getByText(/22 working days x 8 hours/)).toBeInTheDocument();
    expect(calls(fetchMock, 'PUT', '/api/payroll/pay/e9')).toHaveLength(0);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    const sure = screen.getByRole('dialog', { name: 'Save INR 66,000.00 a month for Ishaan Malhotra?' });
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'PUT', '/api/payroll/pay/e9')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'PUT', '/api/payroll/pay/e9')).toEqual({ monthly_in_hand: '66000', confirm: true });
  });

  it('reviews the draft, edits a line with a reason and submits to HR only after OK; charts have a table view', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      '/api/auth/csrf': {},
      'GET /api/payroll': overview,
      'GET /api/payroll/history': history,
      'PATCH /api/payroll/lines/l1': line,
      'POST /api/payroll/runs/r1/submit': {},
    });
    renderApp('/payroll', 'manager');
    const run = await screen.findByRole('region', { name: 'Vikram Natarajan: October 2026' });
    expect(within(run).getByText('INR 42,000.00')).toBeInTheDocument();
    await userEvent.click(within(run).getByRole('button', { name: 'Edit Asha Verma' }));
    const edit = screen.getByRole('dialog', { name: "Edit Asha Verma's line" });
    await userEvent.type(within(edit).getByLabelText(/Adjustment/), '2500');
    await userEvent.type(within(edit).getByLabelText(/Reason/), 'On-call allowance for the release');
    await userEvent.click(within(edit).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls(fetchMock, 'PATCH', '/api/payroll/lines/l1')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'PATCH', '/api/payroll/lines/l1')).toEqual({
      adjustment: '2500',
      reason: 'On-call allowance for the release',
    });
    // Prompt 11: the manager submits to HR; HR approves and admin finalises (prompt11.test.tsx).
    expect(within(run).queryByRole('button', { name: /^Finalise/ })).not.toBeInTheDocument();
    await userEvent.click(within(run).getByRole('button', { name: 'Submit to HR October 2026' }));
    const sure = screen.getByRole('dialog', { name: 'Submit October 2026 for 1 people to HR?' });
    expect(calls(fetchMock, 'POST', '/api/payroll/runs/r1/submit')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, submit' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/payroll/runs/r1/submit')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/payroll/runs/r1/submit')).toEqual({ confirm: true });
    const cost = screen.getByRole('region', { name: 'Team cost per month' });
    await userEvent.click(within(cost).getByRole('button', { name: 'Table' }));
    expect(within(cost).getByRole('table', { name: 'Team cost per month' })).toBeInTheDocument();
  });
});

describe('payslips for employees (Prompt 3, B)', () => {
  it('lists finalised payslips and shows one read only with the breakdown and the PDF', async () => {
    setViewport(390);
    const slip = {
      ...line,
      month_label: 'October 2026',
      employer: 'Lumina Works',
      finalised: true,
      days: [{ date: '2026-10-01', status: 'present', status_label: 'Present', leave_type: '', unpaid: false, hours: '9:00' }],
    };
    mockRoutes({
      ...signedInApi,
      'GET /api/payroll': { ...overview, reviewer: false, scope: 'own', runs: [], team: [] },
      'GET /api/payroll/payslips': { results: [slip] },
      'GET /api/payroll/payslips/l1': slip,
    });
    const first = renderApp('/payroll', 'employee');
    expect(await screen.findByRole('link', { name: 'Open the payslip for October 2026' })).toHaveAttribute('href', '/payroll/payslips/l1');
    expect(screen.queryByRole('button', { name: /Edit|Finalise|Enter pay/ })).not.toBeInTheDocument();
    first.unmount();
    renderApp('/payroll/payslips/l1', 'employee');
    expect(await screen.findByRole('heading', { level: 1, name: 'Payslip: October 2026' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download the PDF (demo)' })).toHaveAttribute('href', '/api/payroll/payslips/l1/pdf');
    expect(screen.getAllByText(rupees(4_200_000)).length).toBeGreaterThan(0);
    expect(screen.getByText(/Loss-of-pay deduction \(1 days x daily rate\)/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Edit|Finalise|Correction/ })).not.toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('formats paise in Indian grouping like the server', () => {
    expect(rupees(4_512_345)).toBe('INR 45,123.45');
    expect(rupees(-5_000)).toBe('-INR 50.00');
    expect(rupees(1_00_00_000_00)).toBe('INR 1,00,00,000.00');
    expect(rupees(null)).toBe('–');
  });
});
