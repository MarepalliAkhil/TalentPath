import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { HrCandidate, MyDocuments, OnboardingDoc, StaffApplication, StaffOffer } from '@/lib/types';
import { navFor } from '@/lib/nav';
import { signedInApi } from './fixtures';
import { axeViolations, renderApp, setViewport } from './utils';

/** Prompt 10: HIRA for HR, new joiners and employees. The compliance list and the document checker are
 * rules (no AI); questions for HR, the offer letter text and the name typed on each document. */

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

const terms = {
  designation: 'Senior Backend Engineer',
  department: 'Engineering',
  location: 'Hyderabad',
  reporting_manager_id: 'm1',
  reporting_manager_name: 'Vikram Natarajan',
  joining_date: '2027-01-04',
  fixed_pay: 2400000,
  variable_pay: 240000,
  joining_bonus: 0,
  total: 2640000,
  display: { fixed_pay: 'INR 24,00,000', variable_pay: 'INR 2,40,000', joining_bonus: 'INR 0', total: 'INR 26,40,000' },
  currency: 'INR' as const,
};

// ---------------------------------------------------------------- compliance (rules, not AI)
const compliance = {
  today: '2026-12-07',
  tracker: [
    {
      kind: 'joiner',
      name: 'Manoj Iyer',
      job: 'Backend Engineer',
      joining_date: '2026-12-21',
      pending: ['PAN card'],
      reupload: ['10th marksheet'],
      waiting_for_hr: ['Degree or provisional certificate'],
      after_joining: [{ document: 'Relieving letter', due_on: '2027-01-06' }],
      overdue_tasks: [],
      link: '/hr/pipeline/a9',
    },
  ],
  flags: [
    {
      code: 'probation_ending',
      person: 'Divya Pillai',
      message: 'Probation ends on 2026-12-20 (joined 2026-06-20).',
      link: '/onboarding/e1',
    },
    {
      code: 'stale_leave',
      person: 'Rahul Das',
      message: 'Casual leave from 2026-12-15 has waited 72 hours (limit 48).',
      link: '/leave/approvals',
    },
  ],
  labels: {
    overdue_document: 'Overdue documents',
    probation_ending: 'Probation ending within 30 days',
    missing_bank_details: 'Missing bank details',
    stale_leave: 'Leave waiting past the escalation limit',
  },
  counts: { overdue_document: 0, probation_ending: 1, missing_bank_details: 0, stale_leave: 1 },
};

describe('HR compliance page (Prompt 10)', () => {
  it('shows who is stuck and the flags with links, and is axe clean', async () => {
    setViewport(390);
    mockRoutes({ ...signedInApi, 'GET /api/hr/compliance': compliance });
    renderApp('/hr/compliance', 'hr');
    expect(await screen.findByRole('heading', { level: 1, name: 'Compliance' })).toBeInTheDocument();
    expect(screen.getByText(/no AI decides anything here/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Manoj Iyer' })).toHaveAttribute('href', '/hr/pipeline/a9');
    expect(screen.getByText(/Relieving letter \(due/)).toBeInTheDocument();
    expect(screen.getByText(/Probation ends on 2026-12-20/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open for Rahul Das' })).toHaveAttribute('href', '/leave/approvals');
    expect(await axeViolations()).toEqual([]);
  });

  it('is only in the HR menu; questions for HR are for everyone signed in', () => {
    expect(navFor('hr').map((i) => i.to)).toContain('/hr/compliance');
    for (const role of ['employee', 'manager', 'recruiter', 'admin', 'candidate'] as const) {
      expect(navFor(role).map((i) => i.to)).not.toContain('/hr/compliance');
    }
    expect(navFor('employee').map((i) => i.to)).toContain('/hr/tickets');
    expect(navFor('admin').map((i) => i.to)).not.toContain('/hr/tickets');
  });
});

// ---------------------------------------------------------------- questions for HR
const ticket = {
  id: 't1',
  subject: 'Can I bring my pet parrot to the office?',
  question: 'Can I bring my pet parrot to the office?',
  status: 'open',
  status_label: 'Open',
  answer: '',
  answered_by: null,
  answered_at: null,
  created_at: '2026-12-07T10:00:00Z',
  asked_by: { name: 'Divya Pillai', role: 'employee' },
};

describe('questions for HR (Prompt 10)', () => {
  it('an employee asks a question', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({ ...signedInApi, 'GET /api/hr/tickets': { results: [] }, 'POST /api/hr/tickets': ticket });
    renderApp('/hr/tickets', 'employee');
    await userEvent.type(await screen.findByLabelText('Your question for HR'), 'Can I bring my pet parrot to the office?');
    await userEvent.click(screen.getByRole('button', { name: 'Send to HR' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/hr/tickets')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/hr/tickets')).toEqual({ question: 'Can I bring my pet parrot to the office?' });
    expect(calls(fetchMock, 'GET', '/api/hr/tickets/all')).toHaveLength(0);
  });

  it('HR answers after OK', async () => {
    setViewport(390);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/hr/tickets/all': { results: [ticket] },
      'POST /api/hr/tickets/t1/answer': { ...ticket, status: 'answered', answer: 'Pets are not allowed.' },
    });
    renderApp('/hr/tickets', 'hr');
    await userEvent.type(await screen.findByLabelText('Answer to Divya Pillai'), 'Pets are not allowed.');
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Send the answer' }));
    const sure = screen.getByRole('dialog', { name: 'Send this answer?' });
    expect(calls(fetchMock, 'POST', '/api/hr/tickets/t1/answer')).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/hr/tickets/t1/answer')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/hr/tickets/t1/answer')).toEqual({ answer: 'Pets are not allowed.', confirm: true });
  });
});

// ---------------------------------------------------------------- the handbook
describe('policies page (Prompt 10)', () => {
  it('groups the handbook by chapter with one anchor per section', async () => {
    setViewport(1280);
    mockRoutes({
      ...signedInApi,
      'GET /api/hr/policies': {
        location: null,
        leave_types: [],
        holidays: [],
        work_policy: null,
        handbook: [
          {
            slug: 'carry-forward',
            chapter: 'Leave policy',
            title: 'Carry forward',
            body: 'Unused earned leave carries forward.',
            audience: 'employee',
          },
          {
            slug: 'hr-exit-procedure',
            chapter: 'HR procedures',
            title: 'Exit procedure (HR only)',
            body: 'Record the exit date.',
            audience: 'hr',
          },
        ],
      },
    });
    const { container } = renderApp('/hr/policies', 'hr');
    expect(await screen.findByRole('heading', { level: 3, name: 'Leave policy' })).toBeInTheDocument();
    expect(container.querySelector('#carry-forward')).toHaveTextContent('Unused earned leave carries forward.');
    expect(container.querySelector('#hr-exit-procedure')).toHaveTextContent('HR only');
    expect(await axeViolations()).toEqual([]);
  });
});

// ---------------------------------------------------------------- the document checker and the typed name
describe('document checker (Prompt 10)', () => {
  it('lists the rule-based flags and records an expiry date when approving', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/hr/pipeline/a1': hrCandidate(),
      'GET /api/applications/a1/interviews': interviewsFor('onboarding'),
      'GET /api/hr/pipeline/a1/document-check': {
        count: 2,
        flags: [
          {
            document_id: 'd1',
            kind: 'pan',
            label: 'PAN card',
            code: 'name_mismatch',
            message: 'PAN card: the name typed for this document does not match the profile name.',
          },
          {
            document_id: 'd1',
            kind: 'pan',
            label: 'PAN card',
            code: 'wrong_type',
            message: 'PAN card: the file name ends in .pdf but the file is image/png.',
          },
        ],
      },
      'POST /api/onboarding/documents/d1/review': doc({ status: 'approved' }),
    });
    renderApp('/hr/pipeline/a1', 'hr');
    const check = await screen.findByRole('region', { name: 'Document check' });
    expect(check).toHaveTextContent('2 things to look at');
    expect(check).toHaveTextContent('does not match the profile name');
    expect(check).toHaveTextContent('Rules, not AI');
    const docs = screen.getByRole('region', { name: 'Joining documents' });
    await userEvent.click(within(docs).getByRole('button', { name: /^Approve/ }));
    const sure = screen.getByRole('dialog', { name: 'Approve: PAN card?' });
    await userEvent.type(within(sure).getByLabelText(/Expiry date/), '2030-05-01');
    await userEvent.click(within(sure).getByRole('button', { name: 'OK' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1/review')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/onboarding/documents/d1/review')).toEqual({
      decision: 'approve',
      reason: '',
      due_on: '',
      expires_on: '2030-05-01',
      confirm: true,
    });
  });

  it('the candidate can type the name on the document; the photo has no such field', async () => {
    setViewport(1280);
    const mine: MyDocuments = {
      results: [
        {
          application: 'a1',
          job: 'Frontend Engineer',
          company: 'Lumina Works',
          documents: [doc({ id: 'd1' }), doc({ id: 'd8', kind: 'passport_photo', label: 'Passport-size photo', needs_id_number: false })],
          summary: { total: 2, counts: { pending: 2 }, resolved: 0, ready: false },
        },
      ],
      id_types: [{ value: 'aadhaar', label: 'Aadhaar' }],
      formats: 'PDF, JPG or PNG, up to 5 MB',
    };
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/onboarding/documents': mine,
      'POST /api/onboarding/documents/d1': doc({ status: 'submitted' }),
    });
    renderApp('/candidate/onboarding', 'candidate');
    await screen.findByRole('heading', { level: 1, name: 'Onboarding' });
    const pan = screen.getByRole('heading', { level: 3, name: 'PAN card' }).closest('li') as HTMLElement;
    const photo = screen.getByRole('heading', { level: 3, name: 'Passport-size photo' }).closest('li') as HTMLElement;
    expect(within(photo).queryByLabelText(/name as written/)).not.toBeInTheDocument();
    await userEvent.upload(within(pan).getByLabelText(/^File/), new File(['%PDF-1.4 x'], 'pan.pdf', { type: 'application/pdf' }));
    await userEvent.type(within(pan).getByLabelText(/^PAN/), 'pqrsx6789k');
    await userEvent.type(within(pan).getByLabelText(/name as written/), 'Ishaan Malhotra');
    await userEvent.click(within(pan).getByRole('button', { name: 'Upload' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/onboarding/documents/d1')).toHaveLength(1));
    const form = bodyOf(fetchMock, 'POST', '/api/onboarding/documents/d1') as FormData;
    expect(form.get('name_on_document')).toBe('Ishaan Malhotra');
  });
});

// ---------------------------------------------------------------- offer letter text
const draftOffer = {
  id: 'o1',
  status: 'draft',
  status_label: 'Draft',
  approval_step: '',
  approval_step_label: '',
  expires_on: '2026-12-21',
  created_at: '2026-12-01T10:00:00Z',
  application: 'a1',
  job: { id: 'j1', title: 'Senior Backend Engineer (Python)' },
  candidate: { code: 'Candidate #7F3A', full_name: 'Asha Verma' },
  terms,
  created_by: 'Meera Iyer',
  approvals: { manager: { name: null, at: null }, hr: { name: null, at: null } },
  rejected: null,
  sent_at: null,
  responded_at: null,
  decline_reason: '',
  revoke_reason: '',
  has_letter: false,
  actions: { edit: true, submit: true, approve: false, reject: false, send: false, revoke: true },
  letter_text: { welcome_paragraph: '', role_summary: '' },
} as unknown as StaffOffer;

describe('offer letter text (Prompt 10)', () => {
  it('HIRA drafts only the welcome and role summary; HR edits and saves; terms are untouched', async () => {
    setViewport(1280);
    const fetchMock = mockRoutes({
      ...signedInApi,
      'GET /api/offers/o1': draftOffer,
      'POST /api/offers/o1/letter-draft': {
        welcome_paragraph: 'Dear Asha, we are delighted to welcome you.',
        role_summary: 'As Senior Backend Engineer you will build services.',
        ai_generated: true,
        note: 'A draft only.',
      },
      'POST /api/offers/o1/letter-text': (b: unknown) => ({ ...draftOffer, letter_text: b }),
    });
    renderApp('/offers/o1', 'hr');
    const section = await screen.findByRole('region', { name: 'Letter text' });
    expect(section).toHaveTextContent('fixed template');
    await userEvent.click(within(section).getByRole('button', { name: 'Draft with HIRA' }));
    expect(await within(section).findByText(/Drafted by HIRA \(AI\)/)).toBeInTheDocument();
    const welcome = within(section).getByLabelText('Welcome paragraph') as HTMLTextAreaElement;
    expect(welcome.value).toBe('Dear Asha, we are delighted to welcome you.');
    expect(calls(fetchMock, 'POST', '/api/offers/o1/letter-text')).toHaveLength(0); // nothing saved by the draft
    await userEvent.type(welcome, ' See you soon.');
    await userEvent.click(within(section).getByRole('button', { name: 'Save letter text' }));
    await waitFor(() => expect(calls(fetchMock, 'POST', '/api/offers/o1/letter-text')).toHaveLength(1));
    expect(bodyOf(fetchMock, 'POST', '/api/offers/o1/letter-text')).toEqual({
      welcome_paragraph: 'Dear Asha, we are delighted to welcome you. See you soon.',
      role_summary: 'As Senior Backend Engineer you will build services.',
    });
    expect(calls(fetchMock, 'PATCH', '/api/offers/o1')).toHaveLength(0); // terms are never sent
    expect(screen.getByText('INR 24,00,000')).toBeInTheDocument();
  });

  it('is read only once the offer left draft', async () => {
    setViewport(1280);
    mockRoutes({
      ...signedInApi,
      'GET /api/offers/o1': {
        ...draftOffer,
        status: 'pending_approval',
        actions: { edit: false, submit: false, approve: false, reject: false, send: false, revoke: true },
        letter_text: { welcome_paragraph: 'Dear Asha, welcome.', role_summary: '' },
      },
    });
    renderApp('/offers/o1', 'hr');
    const section = await screen.findByRole('region', { name: 'Letter text' });
    expect(section).toHaveTextContent('Dear Asha, welcome.');
    expect(within(section).queryByRole('button')).not.toBeInTheDocument();
  });
});
