import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { AssignmentAnalysis, HrCandidate, HrQueue, MyDocuments, OnboardingDoc, StaffApplication, TakeAssignment } from '@/lib/types';
import { publicApi, signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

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

// ---------------------------------------------------------------- B. the candidate takes the assignment
const takeBase: TakeAssignment = {
  state: 'open',
  job: { title: 'Backend Engineer', company: 'Lumina Works' },
  template_name: 'Coding concepts',
  instructions: 'Answer in your own words.',
  window_start: '2026-11-26T04:30:00Z',
  window_end: '2026-11-26T06:30:00Z',
  window_label: 'Thu 26 Nov 2026, 10:00 to 12:00 IST',
  duration_minutes: 30,
  question_count: 2,
  total_marks: 6,
  server_now: new Date().toISOString(),
  started_elsewhere: false,
};
const inProgress: TakeAssignment = {
  ...takeBase,
  state: 'in_progress',
  deadline_at: new Date(Date.now() + 30 * 60_000).toISOString(),
  questions: [
    {
      id: 'q1',
      kind: 'mcq',
      section: 'Concepts',
      prompt: 'Which structure is first in, first out?',
      marks: 2,
      options: ['Stack', 'Queue', 'Tree'],
    },
    { id: 'q2', kind: 'short', section: 'Concepts', prompt: 'What does an index do?', marks: 4 },
  ],
  answers: {},
  time_spent: {},
};

describe('assignment link (Prompt 2, B)', () => {
  it('starts only after OK, shows the timer and the questions, and submits only after OK', async () => {
    setViewport(390);
    let started = false;
    let submitted = false;
    const fetchMock = mockRoutes({
      ...publicApi,
      'GET /api/assignment/tok123': () => (submitted ? { ...inProgress, state: 'submitted' } : started ? inProgress : takeBase),
      'POST /api/assignment/tok123/start': () => {
        started = true;
        return { ...inProgress, key: 'k'.repeat(32) };
      },
      'POST /api/assignment/tok123/answers': () => inProgress,
      'POST /api/assignment/tok123/submit': () => {
        submitted = true;
        return { ...inProgress, state: 'submitted', auto_submitted: false };
      },
    });
    renderApp('/assignment/tok123');
    expect(await screen.findByRole('heading', { level: 1, name: 'Coding concepts' })).toBeInTheDocument();
    expect(screen.getByText(/signals for the recruiter, not proof/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Start the assignment' }));
    const startDialog = screen.getByRole('dialog', { name: 'Start the assignment now?' });
    expect(calls(fetchMock, 'POST', '/api/assignment/tok123/start')).toHaveLength(0);
    await userEvent.click(within(startDialog).getByRole('button', { name: 'OK, start' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/assignment/tok123/start')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/assignment/tok123/start')).toEqual({ confirm: true });
    await waitFor(() => expect(window.sessionStorage.getItem('tp-attempt-tok123')).toBe('k'.repeat(32)));

    expect(await screen.findByRole('timer')).toHaveTextContent(/Time left/);
    await userEvent.click(screen.getByRole('radio', { name: 'Queue' }));
    await userEvent.type(screen.getByLabelText(/What does an index do/), 'It speeds up lookups');
    await userEvent.click(screen.getByRole('button', { name: 'Submit the assignment' }));
    const submitDialog = screen.getByRole('dialog', { name: 'Submit your answers?' });
    await userEvent.click(within(submitDialog).getByRole('button', { name: 'OK, submit' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/assignment/tok123/submit')).toHaveLength(1));
    const sent = bodyOf(fetchMock, 'POST', '/api/assignment/tok123/submit');
    expect(sent.answers).toEqual({ q1: 1, q2: 'It speeds up lookups' });
    expect(sent).toHaveProperty('tab_switches');
    expect(await screen.findByText(/Your assignment is submitted/)).toBeInTheDocument();
  });

  it('says plainly when the window has not opened yet, with no Start button', async () => {
    mockRoutes({ ...publicApi, 'GET /api/assignment/early': { ...takeBase, state: 'before' } });
    renderApp('/assignment/early');
    expect(await screen.findByText(/Your assignment opens Thu 26 Nov 2026/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Start the assignment' })).not.toBeInTheDocument();
  });

  it('refuses a bad link without saying why', async () => {
    mockRoutes({ ...publicApi });
    renderApp('/assignment/forged');
    expect(await screen.findByText(/This assignment link is not valid/)).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------- B. analysis for the recruiter
const analysis: AssignmentAnalysis = {
  application: 'a1',
  job: { id: 'j1', title: 'Backend Engineer' },
  candidate: 'Candidate #7F3A',
  blind: true,
  status: 'assignment',
  attempt: {
    status: 'submitted',
    status_label: 'Submitted',
    template: 'Coding concepts',
    window_label: 'Thu 26 Nov 2026, 10:00 to 12:00 IST',
    started_at: '2026-11-26T04:40:00Z',
    submitted_at: '2026-11-26T05:02:00Z',
    auto_submitted: false,
    duration_minutes: 30,
    time_taken_seconds: 1320,
  },
  score: 4,
  max_score: 6,
  percent: 66.7,
  pass_percent: 60,
  passed: true,
  pending_review: 1,
  sections: [{ section: 'Concepts', score: 4, max: 6, percent: 66.7 }],
  questions: [
    {
      id: 'q2',
      kind: 'short',
      section: 'Concepts',
      prompt: 'What does an index do?',
      marks: 4,
      keywords: ['lookup', 'faster'],
      answer_given: 'It speeds up lookups',
      auto_marks: 2,
      final_marks: 2,
      reviewed: false,
      needs_review: true,
      keywords_found: ['lookup'],
      keywords_missing: ['faster'],
      seconds: 95,
      pastes: 1,
    },
  ],
  signals: {
    tab_switches: 2,
    paste_events: 1,
    time_taken_seconds: 1320,
    note: 'Signals, not proof: talk to the candidate before drawing conclusions.',
  },
  comparison: { submitted: 5, rank: 2, percentile: 75 },
  fit: null,
  can_review: true,
  can_move: true,
};

describe('assignment analysis (Prompt 2, B)', () => {
  it('shows the numbers, labels signals as signals, overrides a mark and moves on only after OK', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/applications/a1/assignment': analysis,
      'POST /api/applications/a1/assignment/review': { ...analysis, score: 5, percent: 83.3, pending_review: 0 },
      'POST /api/applications/a1/status': { id: 'a1', status: 'technical' },
    });
    renderApp('/recruiter/applications/a1/assignment', 'recruiter');
    expect(await screen.findByRole('heading', { level: 1, name: 'Assignment: Candidate #7F3A' })).toBeInTheDocument();
    expect(screen.getByText('66.7%')).toBeInTheDocument();
    expect(screen.getByText('Rank of 5')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Integrity signals' })).toBeInTheDocument();
    expect(screen.getByText(/Signals, not proof/)).toBeInTheDocument();
    expect(screen.getByText(/missing: faster/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    await userEvent.type(screen.getByLabelText('Your mark for question 1'), '3');
    await userEvent.click(screen.getByRole('button', { name: 'Save my marks' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/assignment/review')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/assignment/review')).toEqual({ marks: { q2: 3 } });
    expect(await screen.findByText('83.3%')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Move to Technical interview' }));
    const sure = screen.getByRole('dialog', { name: 'Move Candidate #7F3A to the technical interview?' });
    expect(calls(fetchMock, 'POST', '/api/applications/a1/status')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/status')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/status')).toEqual({ status: 'technical', confirm: true });
  });
});

// ---------------------------------------------------------------- D/E. HR
const doc = (over: Partial<OnboardingDoc>): OnboardingDoc => ({
  id: 'd1',
  kind: 'pan',
  label: 'PAN card',
  instructions: 'A clear scan of the PAN card.',
  status: 'pending',
  status_label: 'Waiting for upload',
  filename: '',
  has_file: false,
  uploads: 0,
  uploaded_at: null,
  reason: '',
  due_on: null,
  is_form: false,
  needs_id_number: true,
  id_type: '',
  id_type_label: '',
  id_number_masked: '',
  can_upload: true,
  ...over,
});

const hrApp: StaffApplication = {
  id: 'a1',
  status: 'onboarding',
  status_label: 'Onboarding',
  created_at: '2026-11-01T10:00:00Z',
  updated_at: '2026-11-20T10:00:00Z',
  resume_filename: 'ishaan.pdf',
  blind: false,
  candidate: {
    id: 'u9',
    code: 'Candidate #7F3A',
    full_name: 'Ishaan Malhotra',
    email: 'ishaan@candidates.example',
    headline: '',
    location: '',
  },
  job: { id: 'j1', title: 'Frontend Engineer', slug: 'frontend' },
  allowed_transitions: ['rejected'],
  actions: [
    { status: 'hired', label: 'Complete onboarding', via: true },
    { status: 'rejected', label: 'Reject', via: false },
  ],
  stage_owner: 'hr',
  fit: null,
  skills: [],
};

const hrDocs: OnboardingDoc[] = [
  doc({
    id: 'd1',
    status: 'submitted',
    status_label: 'Waiting for review',
    filename: 'pan.pdf',
    has_file: true,
    uploads: 1,
    id_number_masked: '••••••789K',
    can_upload: false,
  }),
  doc({
    id: 'd2',
    kind: 'relieving_letter',
    label: 'Relieving letter',
    needs_id_number: false,
    status: 'excused',
    status_label: 'After joining',
    reason: 'Notice period ends next month.',
    due_on: '2026-12-31',
    can_upload: false,
  }),
];

const hrCandidate = (over: Partial<HrCandidate> = {}): HrCandidate => ({
  application: hrApp,
  company: 'Lumina Works',
  rounds: [],
  assignment: { percent: 78, passed: true },
  hr_outcome: { outcome: 'passed', note: '', by: 'Priya Nair', at: '2026-11-15T10:00:00Z' },
  offer: null,
  documents: hrDocs,
  documents_summary: { total: 2, counts: { submitted: 1, excused: 1 }, resolved: 1, ready: false },
  default_manager: { id: 'm1', name: 'Vikram Rao' },
  managers: [
    { id: 'm1', name: 'Vikram Rao', role: 'manager' },
    { id: 'm2', name: 'Kavya Reddy', role: 'manager' },
  ],
  actions: hrApp.actions,
  can_record_outcome: false,
  can_create_offer: false,
  can_complete: false,
  ...over,
});

const interviewsFor = (status: string) => ({
  application: 'a1',
  status,
  hira_enabled: true,
  rounds: [],
  final_round_passed: true,
  can_schedule: false,
  offer: null,
});

describe('HR pipeline (Prompt 2, D and E)', () => {
  it('lists the Sent to HR queue with counts per stage', async () => {
    setViewport(390);
    const queue: HrQueue = {
      stage: 'selected',
      counts: { selected: 2, hr_round: 1, offer: 0, onboarding: 1 },
      labels: { selected: 'Selected (sent to HR)' },
      results: [
        {
          id: 'a7',
          candidate: 'Neha Shah',
          job: { id: 'j1', title: 'Frontend Engineer' },
          company: 'Lumina Works',
          stage: 'selected',
          stage_label: 'Selected (sent to HR)',
          since: '2026-11-24T10:00:00Z',
          hr_round: null,
          hr_outcome: '',
          offer: null,
          documents: null,
        },
      ],
    };
    mockRoutes({ ...signedInApi, 'GET /api/hr/pipeline': queue });
    renderApp('/hr/pipeline', 'hr');
    expect(await screen.findByRole('heading', { level: 1, name: 'Hiring pipeline' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Neha Shah' })).toHaveAttribute('href', '/hr/pipeline/a7');
    expect(screen.getByRole('tab', { name: /Sent to HR 2/ })).toHaveAttribute('aria-selected', 'true');
    expect(await axeViolations()).toEqual([]);
  });

  it('is HR only', async () => {
    mockRoutes({ ...signedInApi });
    renderApp('/hr/pipeline', 'recruiter');
    expect(await screen.findByRole('heading', { level: 1 })).not.toHaveTextContent('Hiring pipeline');
  });

  it('records the HR round outcome only after OK', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/hr/pipeline/a1': hrCandidate({
        application: {
          ...hrApp,
          status: 'hr_round',
          status_label: 'HR round',
          actions: [{ status: 'rejected', label: 'Reject', via: false }],
        },
        hr_outcome: { outcome: '', note: '', by: null, at: null },
        documents: [],
        can_record_outcome: true,
      }),
      'GET /api/applications/a1/interviews': interviewsFor('hr_round'),
      'POST /api/applications/a1/hr-outcome': { hr_outcome: 'passed' },
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'HR round outcome' });
    await userEvent.type(within(section).getByLabelText(/Note/), 'Clear on joining date.');
    await userEvent.click(within(section).getByRole('button', { name: 'Record the outcome' }));
    const sure = screen.getByRole('dialog', { name: 'Record the HR round as passed?' });
    expect(calls(fetchMock, 'POST', '/api/applications/a1/hr-outcome')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/hr-outcome')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/hr-outcome')).toEqual({
      outcome: 'passed',
      note: 'Clear on joining date.',
      confirm: true,
    });
  });

  it('shows ID numbers masked and asks for a re-upload with a reason, after OK', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/hr/pipeline/a1': hrCandidate(),
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
      'POST /api/onboarding/documents/d1/review': doc({ status: 'reupload' }),
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const docs = await screen.findByRole('region', { name: 'Joining documents' });
    expect(within(docs).getByText(/••••••789K/)).toBeInTheDocument();
    expect(within(docs).getByRole('link', { name: /Open the file/ })).toHaveAttribute('href', '/api/onboarding/documents/d1/file');
    expect(within(docs).getByText(/Notice period ends next month/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    await userEvent.click(within(docs).getByRole('button', { name: /Request re-upload/ }));
    const ask = screen.getByRole('dialog', { name: 'Request re-upload: PAN card' });
    await userEvent.type(within(ask).getByLabelText(/What should the candidate fix/), 'The scan is cut off at the bottom.');
    await userEvent.click(within(ask).getByRole('button', { name: 'Continue' }));
    const sure = screen.getByRole('dialog', { name: 'Request re-upload: PAN card: are you sure?' });
    expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1/review')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1/review')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/onboarding/documents/d1/review')).toEqual({
      decision: 'reupload',
      reason: 'The scan is cut off at the bottom.',
      due_on: '',
      confirm: true,
    });
  });

  it('Complete onboarding waits for every document', async () => {
    setViewport(1280);
    mockRoutes({
      ...signedInApi,
      'GET /api/hr/pipeline/a1': hrCandidate(),
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'Complete onboarding' });
    expect(within(section).getByRole('button', { name: 'Complete onboarding' })).toBeDisabled();
    expect(within(section).getByText('Approve or excuse every document first.')).toBeInTheDocument();
  });

  it('Complete onboarding makes an employee after OK, with the chosen reporting manager', async () => {
    setViewport(1280);
    let completed = false;
    const ready = hrCandidate({
      documents: hrDocs.map((d) => (d.id === 'd1' ? { ...d, status: 'approved', status_label: 'Approved' } : d)),
      documents_summary: { total: 2, counts: { approved: 1, excused: 1 }, resolved: 2, ready: true },
      can_complete: true,
    });
    const fetchMock = mockRoutes({
      ...signedInApi,
      // After completing, the server answers with the application at Employee (the section goes away).
      'GET /api/hr/pipeline/a1': () =>
        completed
          ? { ...ready, application: { ...hrApp, status: 'hired', status_label: 'Employee', actions: [] }, can_complete: false }
          : ready,
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
      // D-165: the reporting manager comes from the people picker (managers only; pending invites disabled).
      'GET /api/people/picker': {
        results: [
          {
            id: 'm1',
            name: 'Vikram Rao',
            email: 'v@x.test',
            role: 'manager',
            role_label: 'Manager',
            department: null,
            status: 'active',
            selectable: true,
          },
          {
            id: 'm2',
            name: 'Kavya Reddy',
            email: 'k@x.test',
            role: 'manager',
            role_label: 'Manager',
            department: null,
            status: 'active',
            selectable: true,
          },
          {
            id: 'm3',
            name: 'New Manager',
            email: 'n@x.test',
            role: 'manager',
            role_label: 'Manager',
            department: null,
            status: 'invite_pending',
            selectable: false,
          },
        ],
      },
      'POST /api/applications/a1/onboarding/complete': () => {
        completed = true;
        return { employee: { id: 'e9', code: 'LW1031', name: 'Ishaan Malhotra' } };
      },
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'Complete onboarding' });
    const select = await within(section).findByLabelText(/^Reporting manager/);
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Kavya Reddy' })).toBeInTheDocument());
    expect(within(select).getByRole('option', { name: /New Manager \(Invite pending\)/ })).toBeDisabled();
    await userEvent.selectOptions(select, 'm2');
    await userEvent.click(within(section).getByRole('button', { name: 'Complete onboarding' }));
    const sure = screen.getByRole('dialog', { name: 'Complete onboarding?' });
    expect(sure).toHaveTextContent('welcome email');
    expect(calls(fetchMock, 'POST', '/api/applications/a1/onboarding/complete')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, complete' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/onboarding/complete')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/onboarding/complete')).toEqual({ manager_id: 'm2', confirm: true });
    expect(await screen.findByText(/Ishaan Malhotra is now an employee: LW1031/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'See the onboarding checklist' })).toHaveAttribute('href', '/onboarding/e9');
    // Still there once the page has reloaded the application at Employee.
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Complete onboarding' })).not.toBeInTheDocument());
    expect(screen.getByText(/Ishaan Malhotra is now an employee: LW1031/)).toBeInTheDocument();
  });

  it('Complete onboarding prefills the suggested manager and lets HR skip it (D-165)', async () => {
    setViewport(1280);
    const ready = hrCandidate({
      documents: hrDocs.map((d) => (d.id === 'd1' ? { ...d, status: 'approved', status_label: 'Approved' } : d)),
      documents_summary: { total: 2, counts: { approved: 1, excused: 1 }, resolved: 2, ready: true },
      can_complete: true,
      default_manager: { id: 'm1', name: 'Vikram Rao' },
    });
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/hr/pipeline/a1': ready,
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
      'GET /api/people/picker': {
        results: [
          {
            id: 'm1',
            name: 'Vikram Rao',
            email: 'v@x.test',
            role: 'manager',
            role_label: 'Manager',
            department: null,
            status: 'active',
            selectable: true,
          },
        ],
      },
      'POST /api/applications/a1/onboarding/complete': { employee: { id: 'e9', code: 'LW1031', name: 'Ishaan Malhotra' } },
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'Complete onboarding' });
    const select = await within(section).findByLabelText(/^Reporting manager/);
    await waitFor(() => expect(select).toHaveValue('m1'));
    await userEvent.selectOptions(select, '');
    expect(within(section).getByRole('button', { name: 'Use Vikram Rao as the reporting manager' })).toBeInTheDocument();
    await userEvent.click(within(section).getByRole('button', { name: 'Complete onboarding' }));
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'Complete onboarding?' })).getByRole('button', { name: 'OK, complete' }),
    );
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/onboarding/complete')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/onboarding/complete')).toEqual({ manager_id: null, confirm: true });
  });
});

// ---------------------------------------------------------------- E. the candidate's documents
const mine: MyDocuments = {
  results: [
    {
      application: 'a1',
      job: 'Frontend Engineer',
      company: 'Lumina Works',
      documents: [
        doc({ id: 'd1' }),
        doc({
          id: 'd3',
          kind: 'address_proof',
          label: 'Address proof',
          needs_id_number: false,
          status: 'reupload',
          status_label: 'Upload again',
          reason: 'The scan is cut off at the bottom.',
          filename: 'address.jpg',
          has_file: true,
        }),
        doc({ id: 'd4', kind: 'bank_details', label: 'Bank details', needs_id_number: false, is_form: true }),
      ],
      summary: { total: 3, counts: { pending: 2, reupload: 1 }, resolved: 0, ready: false },
    },
  ],
  id_types: [{ value: 'aadhaar', label: 'Aadhaar' }],
  formats: 'PDF, JPG or PNG, up to 5 MB',
};

const card = (name: string) => screen.getByRole('heading', { level: 3, name }).closest('li') as HTMLElement;

describe('HR demo fast track (D-168)', () => {
  it('moves a Selected candidate to Onboarding with one button after OK', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/demo/config': { demo_mode: true, accounts: [], upload_limit_bytes: null, fast_track: true },
      'GET /api/hr/pipeline/a1': hrCandidate({
        application: { ...hrApp, status: 'selected', status_label: 'Selected', actions: [] },
        documents: [],
      }),
      'GET /api/applications/a1/interviews': interviewsFor('selected'),
      'POST /api/applications/a1/fast-track/onboarding': { status: 'onboarding' },
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'Demo fast track' });
    await userEvent.click(within(section).getByRole('button', { name: 'Move to Onboarding (demo)' }));
    const sure = screen.getByRole('dialog', { name: /Move .* to Onboarding\?/ });
    expect(calls(fetchMock, 'POST', '/api/applications/a1/fast-track/onboarding')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, move' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/fast-track/onboarding')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/fast-track/onboarding')).toEqual({ confirm: true });
  });

  it('completes onboarding without the documents, with the chosen manager', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/demo/config': { demo_mode: true, accounts: [], upload_limit_bytes: null, fast_track: true },
      'GET /api/hr/pipeline/a1': hrCandidate({ can_complete: false }),
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
      'GET /api/people/picker': {
        results: [
          {
            id: 'm1',
            name: 'Vikram Rao',
            email: 'v@x.test',
            role: 'manager',
            role_label: 'Manager',
            department: null,
            status: 'active',
            selectable: true,
          },
        ],
      },
      'POST /api/applications/a1/fast-track/complete': { employee: { id: 'e9', code: 'LW1031', name: 'Ishaan Malhotra' } },
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const section = await screen.findByRole('region', { name: 'Complete onboarding' });
    const button = await within(section).findByRole('button', { name: 'Complete onboarding now (demo)' });
    expect(button).toBeEnabled();
    await userEvent.click(button);
    const sure = screen.getByRole('dialog', { name: 'Complete onboarding?' });
    expect(sure).toHaveTextContent('due after joining');
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, complete' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/applications/a1/fast-track/complete')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/applications/a1/fast-track/complete')).toEqual({ manager_id: 'm1', confirm: true });
  });
});

describe('candidate onboarding page (Prompt 2, E)', () => {
  it('lists the documents, shows HR’s reason and is axe clean at 390 px', async () => {
    setViewport(390);
    mockRoutes({ ...signedInApi, 'GET /api/onboarding/documents': mine });
    renderApp('/candidate/onboarding', 'candidate');
    expect(await screen.findByRole('heading', { level: 1, name: 'Onboarding' })).toBeInTheDocument();
    expect(card('Address proof')).toHaveTextContent('HR asked you to upload it again: The scan is cut off at the bottom.');
    expect(await axeViolations()).toEqual([]);
  });

  it('stops files over 5 MB before upload and sends the file with the PAN', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/onboarding/documents': mine,
      'POST /api/onboarding/documents/d1': doc({ status: 'submitted' }),
    });
    renderApp('/candidate/onboarding', 'candidate');
    await screen.findByRole('heading', { level: 1, name: 'Onboarding' });
    const pan = card('PAN card');
    const big = new File([new Uint8Array(5 * 1024 * 1024 + 1)], 'pan.pdf', { type: 'application/pdf' });
    await userEvent.upload(within(pan).getByLabelText(/^File/), big);
    await userEvent.type(within(pan).getByLabelText(/^PAN/), 'pqrsx6789k');
    await userEvent.click(within(pan).getByRole('button', { name: 'Upload' }));
    expect(within(pan).getByText('That file is larger than 5 MB.')).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1')).toHaveLength(0);

    const small = new File(['%PDF-1.4 synthetic'], 'pan.pdf', { type: 'application/pdf' });
    await userEvent.upload(within(pan).getByLabelText(/^File/), small);
    await userEvent.click(within(pan).getByRole('button', { name: 'Upload' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1')).toHaveLength(1));
    const form = bodyOf(fetchMock, 'POST', '/api/onboarding/documents/d1') as FormData;
    expect((form.get('file') as File).name).toBe('pan.pdf');
    expect(form.get('id_number')).toBe('PQRSX6789K');
    expect(await screen.findByText('PAN card sent to HR for review.')).toBeInTheDocument();
  });

  it('sends bank details as a form and clears the account number afterwards', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/onboarding/documents': mine,
      'POST /api/onboarding/documents/d4': doc({ id: 'd4', status: 'submitted' }),
    });
    renderApp('/candidate/onboarding', 'candidate');
    await screen.findByRole('heading', { level: 1, name: 'Onboarding' });
    const bank = card('Bank details');
    await userEvent.type(within(bank).getByLabelText(/Account holder name/), 'Ishaan Malhotra');
    await userEvent.type(within(bank).getByLabelText(/Bank name/), 'Demo Bank');
    await userEvent.type(within(bank).getByLabelText(/IFSC/), 'demo0001234');
    await userEvent.type(within(bank).getByLabelText(/Account number/), '000123456789');
    await userEvent.click(within(bank).getByRole('button', { name: 'Save bank details' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d4')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/onboarding/documents/d4')).toEqual({
      holder: 'Ishaan Malhotra',
      bank: 'Demo Bank',
      ifsc: 'DEMO0001234',
      account: '000123456789',
    });
    await waitFor(() => expect(within(card('Bank details')).getByLabelText(/Account number/)).toHaveValue(''));
  });
});
