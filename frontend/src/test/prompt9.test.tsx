import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BiasCheck, CandidateSummaryPanel, InterviewKitPanel, MessageDraftPanel, ResumeFeedbackPanel } from '@/components/HiraCopilot';
import { signedInApi } from './fixtures';
import { axeViolations, renderApp, renderWith, setViewport } from './utils';

/** Prompt 9: HIRA as career coach (practice interviews, resume feedback) and recruiter copilot (wording
 * check, job description draft, candidate summary, message drafts, interview kits). Drafts never publish
 * or send by themselves: every write is a card the person confirms. */

type Handler = unknown | ((body: unknown) => unknown);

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

function bodyOf(mock: ReturnType<typeof mockRoutes>, method: string, path: string, index = 0) {
  return JSON.parse(String((calls(mock, method, path)[index][1] as RequestInit).body));
}

const api = { ...signedInApi, '/api/auth/csrf': {}, '/api/candidate/dashboard': {} };
const card = (id: string, summary: string) => ({
  id,
  tool: 'propose_candidate_message',
  summary,
  status: 'pending',
  approval: 'Read it first: it goes to the candidate when you confirm.',
  expires_at: '2026-12-07T11:00:00+05:30',
  result: null,
});

const question = (index: number) => ({ index, text: `Explain Python to a new teammate (${index})` });
const practice = (answered: number, done = false) => ({
  id: 'm1',
  job: { id: 'j1', title: 'Platform Engineer' },
  round_type: 'technical',
  status: done ? 'done' : 'active',
  total: 5,
  answered,
  question: done ? null : question(answered + 1),
  feedback: Array.from({ length: answered }, (_, i) => ({
    question: `Q${i + 1}`,
    score: 3,
    strengths: ['Gave a real example.'],
    gaps: ['Not covered yet: generators.'],
    model_outline: ['Cover generators.', 'Close with a concrete example and its result.'],
    note: 'You covered 2 of 5 key points.',
  })),
  summary: done
    ? { practice_average: 3, out_of: 5, best_question: 'Q1', work_on: ['generators'], next_steps: ['Practise out loud.'] }
    : null,
  practice_only:
    'Practice only. Your answers and scores are private to you: recruiters never see them and they never affect an application.',
  created_at: '2026-12-07T10:00:00+05:30',
});

beforeEach(() => setViewport(1280));
afterEach(() => {
  delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
});

describe('practice interview (candidates)', () => {
  it('asks one question at a time, gives feedback and says it is practice only', async () => {
    let answered = 0;
    const fetchMock = mockRoutes({
      ...api,
      'GET /api/ai/coach/practice': {
        results: [],
        jobs: [{ id: 'j1', title: 'Platform Engineer', applied: true }],
        round_types: ['technical', 'hr', 'behavioural'],
      },
      'POST /api/ai/coach/practice': () => practice(0),
      'POST /api/ai/coach/practice/m1/answer': () => {
        answered += 1;
        return practice(answered, answered === 5);
      },
      '/api/ai/coach/interview-prep': { rounds: [], general: [] },
    });
    const { container } = renderApp('/practice', 'candidate');
    expect(await screen.findByRole('heading', { level: 1, name: 'Practice interview' })).toBeInTheDocument();
    await userEvent.selectOptions(await screen.findByLabelText('Job'), 'j1');
    await userEvent.selectOptions(screen.getByLabelText('Round'), 'technical');
    await userEvent.click(screen.getByRole('button', { name: 'Start practice' }));
    expect(bodyOf(fetchMock, 'POST', '/api/ai/coach/practice')).toEqual({ job_id: 'j1', round_type: 'technical' });
    expect(await screen.findByText(/Question 1 of 5/)).toBeInTheDocument();
    expect(screen.getByText(/recruiters never see them/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Answer by voice' })).toBeNull(); // no speech recognition in jsdom
    await userEvent.type(screen.getByLabelText('Your answer'), 'Python has lists and dicts; in my project I used generators.');
    await userEvent.click(screen.getByRole('button', { name: 'Submit answer' }));
    expect(await screen.findByText(/Question 2 of 5/)).toBeInTheDocument();
    expect(screen.getByText('Practice score: 3 of 5')).toBeInTheDocument();
    expect(screen.getByText('Cover generators.')).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('offers voice input where the browser supports it', async () => {
    class FakeRecognition {
      lang = '';
      interimResults = false;
      onresult: ((e: { results: { transcript: string }[][] }) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      start() {
        this.onresult?.({ results: [[{ transcript: 'I built an API' }]] });
        this.onend?.();
      }
      stop() {}
    }
    (window as unknown as Record<string, unknown>).webkitSpeechRecognition = FakeRecognition;
    mockRoutes({
      ...api,
      'GET /api/ai/coach/practice': { results: [], jobs: [{ id: 'j1', title: 'Platform Engineer', applied: false }], round_types: ['hr'] },
      'POST /api/ai/coach/practice': () => practice(0),
      '/api/ai/coach/interview-prep': { rounds: [], general: [] },
    });
    renderApp('/practice?job=j1&round=hr', 'candidate');
    await userEvent.click(await screen.findByRole('button', { name: 'Start practice' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Answer by voice' }));
    expect(screen.getByLabelText('Your answer')).toHaveValue('I built an API');
  });

  it('shows preparation for the candidate’s own rounds', async () => {
    mockRoutes({
      ...api,
      'GET /api/ai/coach/practice': { results: [], jobs: [], round_types: ['technical'] },
      '/api/ai/coach/interview-prep': {
        rounds: [
          {
            job: 'Platform Engineer',
            round: 'Technical interview',
            stage: 'technical',
            duration_minutes: 60,
            mode: 'Video call',
            when: 'Tue 15 Dec 2026, 10:00 IST',
            what_to_expect: 'A 60-minute conversation with two engineers.',
            how_to_prepare: ['Expect questions on the job’s skills: Python, Django.'],
            practice_link: '/practice?job=j1&round=technical',
          },
        ],
        general: [],
      },
    });
    renderApp('/practice', 'candidate');
    expect(await screen.findByText(/Technical interview · Platform Engineer/)).toBeInTheDocument();
    expect(screen.getByText(/never shares assignment questions/)).toBeInTheDocument();
  });

  it('is only in the candidate menu', async () => {
    mockRoutes({ ...api });
    renderApp('/candidate', 'candidate');
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'Practice interview' })).toHaveAttribute('href', '/practice');
  });
});

describe('resume feedback', () => {
  it('shows matched and missing skills, rewrites to copy and tips, and edits nothing', async () => {
    const fetchMock = mockRoutes({
      'POST /api/ai/coach/resume-feedback': {
        job: { id: 'j1', title: 'Platform Engineer', slug: 'platform-engineer' },
        source: 'profile',
        matched: ['Python', 'Django'],
        missing_required: ['Kubernetes'],
        missing_nice: [],
        weak_bullets: [
          {
            line: 'Responsible for various backend things',
            issues: ['Starts with a weak phrase; lead with what you did.'],
            suggestion: 'Delivered backend things, which [result: what improved, by how much, or for whom].',
          },
        ],
        tips: ['Add a Projects section with a clear heading.'],
        note: 'Suggestions are drafts for you to copy. HIRA never edits your resume or applications.',
      },
    });
    renderWith(
      <MemoryRouter>
        <ResumeFeedbackPanel jobId="j1" />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Get resume feedback' }));
    expect(await screen.findByText(/Missing required:/)).toHaveTextContent('Kubernetes');
    expect(screen.getByText('“Responsible for various backend things”')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copy rewrite' })).toBeInTheDocument();
    expect(screen.getByText(/HIRA never edits your resume/)).toBeInTheDocument();
    expect(calls(fetchMock, 'PATCH', '/api/career/profile')).toHaveLength(0);
  });
});

describe('recruiter copilot', () => {
  it('shows the wording check inline with neutral alternatives', async () => {
    mockRoutes({
      'POST /api/ai/copilot/bias-check': {
        flags: [
          {
            field: 'description',
            term: 'rockstar',
            start: 10,
            end: 18,
            category: 'gendered',
            category_label: 'Gendered wording',
            suggestion: 'skilled engineer',
            why: 'Coded as masculine.',
          },
        ],
        count: 1,
      },
    });
    renderWith(<BiasCheck fields={{ description: 'We want a rockstar.' }} />);
    const region = screen.getByRole('region', { name: 'Wording check' });
    expect(await within(region).findByText('“rockstar”')).toBeInTheDocument();
    expect(region).toHaveTextContent('try “skilled engineer”');
  });

  it('drafts the job description into empty fields only', async () => {
    const fetchMock = mockRoutes({
      ...api,
      '/api/job-levels': [{ id: 'lv1', name: 'Senior', rank: 40 }],
      '/api/companies': [],
      '/api/hiring-managers': [],
      'POST /api/ai/copilot/bias-check': { flags: [], count: 0 },
      'POST /api/ai/copilot/job-description': {
        title: 'Platform Engineer',
        description: 'We are hiring a Senior Platform Engineer.',
        about_team: 'The team owns its work end to end.',
        responsibilities: ['Build services.', 'Review code.'],
        required_qualifications: ['Hands-on experience with Python.'],
        preferred_qualifications: ['Experience with Docker.'],
        benefits: ['Health insurance.'],
        bias_flags: [],
        ai_generated: false,
      },
    });
    renderApp('/recruiter/jobs/new', 'recruiter');
    const draft = await screen.findByRole('button', { name: 'Draft with HIRA' });
    expect(draft).toBeDisabled(); // needs a title first
    await userEvent.type(screen.getByLabelText(/Job title/), 'Platform Engineer');
    fireEvent.change(screen.getByLabelText('About the team'), { target: { value: 'My own words.' } });
    await userEvent.click(draft);
    await waitFor(() => expect(screen.getByLabelText(/^Description/)).toHaveValue('We are hiring a Senior Platform Engineer.'));
    expect(screen.getByLabelText('About the team')).toHaveValue('My own words.'); // not replaced
    expect(screen.getByLabelText('Responsibilities (one per line)')).toHaveValue('Build services.\nReview code.');
    expect(bodyOf(fetchMock, 'POST', '/api/ai/copilot/job-description').title).toBe('Platform Engineer');
    expect(screen.getByText(/HIRA drafted: description/)).toBeInTheDocument();
    expect(calls(fetchMock, 'POST', '/api/jobs')).toHaveLength(0); // nothing saved or published
    expect(await screen.findByText('No biased wording found.')).toBeInTheDocument();
  });

  it('summarises an application from skills and the score only', async () => {
    mockRoutes({
      '/api/ai/copilot/applications/a1/summary': {
        application_id: 'a1',
        candidate: 'Candidate #7F3A',
        summary: 'Strengths: required skills shown: Python (in projects).\nGaps: missing required skills: SQL.',
        strengths: [{ skill: 'Python', evidence: 'projects' }],
        gaps: ['SQL'],
        experience_years: null,
        ai_generated: true,
        note: 'Built only from parsed skills, experience and the fit score’s explanation.',
      },
    });
    renderWith(<CandidateSummaryPanel appId="a1" />);
    await userEvent.click(screen.getByRole('button', { name: 'Summarise with HIRA' }));
    expect(await screen.findByText(/missing required skills: SQL/)).toBeInTheDocument();
    expect(screen.getByText(/AI generated/)).toBeInTheDocument();
  });

  it('drafts a message, lets the recruiter edit it, and sends only after Confirm', async () => {
    const fetchMock = mockRoutes({
      'POST /api/ai/copilot/applications/a1/message-draft': {
        kind: 'rejection',
        subject: 'Your application for Platform Engineer',
        body: 'Hi [first name],\n\nThank you for applying.',
        ai_generated: false,
      },
      'POST /api/ai/copilot/applications/a1/message': (b: unknown) =>
        card('p1', `Send "${(b as { subject: string }).subject}" to Candidate #7F3A?`),
      'POST /api/ai/proposals/p1/confirm': { ...card('p1', 'x'), status: 'done', result: { summary: 'Sent to Candidate #7F3A.' } },
    });
    renderWith(<MessageDraftPanel appId="a1" />);
    await userEvent.selectOptions(screen.getByLabelText('Email'), 'rejection');
    await userEvent.click(screen.getByRole('button', { name: 'Draft with HIRA' }));
    const subject = await screen.findByLabelText('Subject');
    await userEvent.clear(subject);
    await userEvent.type(subject, 'About your application');
    await userEvent.click(screen.getByRole('button', { name: 'Review and send' }));
    expect(bodyOf(fetchMock, 'POST', '/api/ai/copilot/applications/a1/message').subject).toBe('About your application');
    const confirm = within(await screen.findByRole('group', { name: 'Needs your confirmation' }));
    expect(calls(fetchMock, 'POST', '/api/ai/proposals/p1/confirm')).toHaveLength(0); // not sent yet
    await userEvent.click(confirm.getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText('Sent to Candidate #7F3A.')).toBeInTheDocument();
  });

  it('drafts an interview kit that is saved only through a card', async () => {
    const fetchMock = mockRoutes({
      'GET /api/ai/copilot/rounds/r1/kit': {
        round_id: 'r1',
        round: 'Technical',
        exists: false,
        questions: [],
        rubric: [],
        source: '',
        status: '',
        updated_at: null,
      },
      'POST /api/ai/copilot/rounds/r1/kit-draft': {
        kit: { questions: [{ text: 'Explain Django to a new teammate.', skill: 'Django', look_for: ['models'] }] },
        proposal: { ...card('k1', 'Save this draft interview kit for Technical: 1 questions?'), tool: 'propose_interview_kit' },
      },
    });
    renderWith(<InterviewKitPanel roundId="r1" canEdit />);
    expect(await screen.findByText('No kit yet.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Draft a kit with HIRA' }));
    expect(await screen.findByText('Explain Django to a new teammate.')).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Needs your confirmation' })).toBeInTheDocument();
    expect(calls(fetchMock, 'PUT', '/api/ai/copilot/rounds/r1/kit')).toHaveLength(0);
  });

  it('shows the kit read-only to people who cannot edit the plan', async () => {
    mockRoutes({
      'GET /api/ai/copilot/rounds/r1/kit': {
        round_id: 'r1',
        round: 'Technical',
        exists: true,
        questions: [{ text: 'Walk me through a project.', skill: '', look_for: [] }],
        rubric: [{ criterion: 'Problem solving', look_for: [], levels: {} }],
        source: 'hira',
        status: 'draft',
        updated_at: null,
      },
    });
    renderWith(<InterviewKitPanel roundId="r1" canEdit={false} />);
    expect(await screen.findByText('Walk me through a project.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Draft a kit with HIRA' })).toBeNull();
  });
});
