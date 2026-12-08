import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import schemaJson from '@shared/application_schema.json';
import { APPLY_SCHEMA } from '@/lib/applySchema';
import { STEPS, stepErrors, type ApplyContext, type FormState } from '@/lib/applyForm';
import type { ChatState } from '@/lib/applyChat';
import { job, publicApi } from './fixtures';
import { axeViolations, renderApp } from './utils';

/** Prompt 12 (AI Prompt 5): Apply with HIRA, the conversational application (D-144). */

type Value = unknown | ((body: unknown) => unknown);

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
const callsTo = (mock: FetchMock, method: string, path: string) =>
  mock.mock.calls.filter(
    ([input, init]) => String(input).split('?')[0] === path && ((init as RequestInit | undefined)?.method ?? 'GET') === method,
  );
const bodyOf = (mock: FetchMock, method: string, path: string, n = 0) =>
  JSON.parse(String((callsTo(mock, method, path)[n][1] as RequestInit).body));

afterEach(() => {
  vi.unstubAllGlobals();
});

const CHAT = `/api/apply-chat/jobs/${job.slug}`;

function state(extra: Partial<ChatState> = {}): ChatState {
  return {
    job: { slug: job.slug, title: job.title },
    language: 'en',
    stage: 'fields',
    asking: {
      key: 'compensation.notice_period',
      label: 'Notice period',
      kind: 'choice',
      input: 'text',
      optional: false,
      chips: [
        { value: 'immediate', label: 'Immediate' },
        { value: '30', label: '30 days' },
      ],
    },
    proposed: null,
    checklist: [],
    checklist_chips: [{ value: 'confirm_all', label: 'Confirm all' }],
    resume: { profile_filename: 'cv.pdf', chips: [] },
    fit_chips: [],
    fit: null,
    review: null,
    submitted: null,
    progress: { done: 12, total: 20 },
    mode: 'rules',
    ai: { available: false, consented: false },
    retention_days: 90,
    draft_days: 14,
    messages: [
      { role: 'hira', text: "Hi, I'm HIRA.", at: '2026-12-08T10:00:00Z' },
      { role: 'hira', text: 'What is your notice period?', at: '2026-12-08T10:00:01Z' },
    ],
    ...extra,
  };
}

describe('one schema for the form and the chat', () => {
  it('takes the form steps and every required-field check from shared/application_schema.json', () => {
    expect(STEPS).toEqual(schemaJson.steps);
    const empty = {
      personal: { phone: '', current_city: '', willing_to_relocate: '', date_of_birth: '' },
      education: {
        highest_qualification: '',
        college: '',
        branch: '',
        graduation_year: '',
        score_type: 'cgpa',
        score: '',
        tenth_percentage: '',
        twelfth_percentage: '',
      },
      experience: { status: 'experienced', roles: [], total_years: '' },
      compensation: { current_ctc_lpa: '', expected_ctc_lpa: '', notice_period: '', earliest_joining: '' },
      links: { linkedin_url: '', github_url: '', portfolio_url: '' },
      answers: {},
      use_profile_resume: true,
      cover_letter: '',
      declarations: { info_true: false, accept_terms: false },
    } as unknown as FormState;
    const ctx = {
      job: { screening_questions: [{ id: 'q1', text: 'Shifts?', kind: 'yes_no', required: true }] },
    } as unknown as ApplyContext;
    for (let step = 0; step < STEPS.length; step += 1) {
      const errors = stepErrors(step, empty, ctx, null);
      for (const field of APPLY_SCHEMA.fields.filter((f) => f.step === step && f.required && f.kind !== 'resume')) {
        if (field.key === 'answers.*') expect(errors['answers.q1']).toBe(field.error);
        else if (!['education.score_type', 'experience.status'].includes(field.key)) expect(errors[field.key], field.key).toBe(field.error);
      }
    }
  });
});

describe('Apply with HIRA', () => {
  it('sits beside Apply on every open job page', async () => {
    mockRoutes(publicApi);
    renderApp(`/jobs/${job.slug}`);
    const chat = await screen.findByRole('link', { name: 'Apply with HIRA (chat, about 3 minutes)' });
    expect(chat).toHaveAttribute('href', `/jobs/${job.slug}/apply-chat`);
    expect(screen.getByRole('link', { name: /Apply now/ })).toHaveAttribute('href', `/jobs/${job.slug}/apply`);
  });

  it('signs a new candidate up by email code; the password goes only to a secure field', async () => {
    const fetchMock = mockRoutes({
      ...publicApi,
      'POST /api/apply-chat/start': { detail: 'If that email can be used, a 6-digit code is on its way.' },
      'POST /api/apply-chat/verify': { ticket: 't1', email: 'new@test.example' },
      'POST /api/apply-chat/account': { user: { id: 'u1', role: 'candidate' } },
      '/api/auth/csrf': { detail: 'ok' },
    });
    renderApp(`/jobs/${job.slug}/apply-chat`);
    const sheet = await screen.findByRole('region', { name: 'Apply with HIRA' });
    expect(sheet.className).toContain('fixed inset-0'); // a full-screen sheet on phones
    expect(within(sheet).getByRole('link', { name: 'Sign in' })).toHaveAttribute(
      'href',
      `/login?next=${encodeURIComponent(`/jobs/${job.slug}/apply-chat`)}`,
    );
    await userEvent.type(screen.getByLabelText(/Your email/), 'new@test.example');
    await userEvent.click(screen.getByRole('button', { name: 'Send me a code' }));
    await userEvent.type(await screen.findByLabelText(/6-digit code/), '123456');
    await userEvent.click(screen.getByRole('button', { name: 'Check the code' }));
    const password = await screen.findByLabelText(/^Password/);
    expect(password).toHaveAttribute('type', 'password');
    await userEvent.type(screen.getByLabelText(/Full name/), 'New Person');
    await userEvent.type(password, 'Sunflower-Kite-7391!');
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Create my account' }));
    await waitFor(() => expect(callsTo(fetchMock, 'POST', '/api/apply-chat/account')).toHaveLength(1));
    const start = bodyOf(fetchMock, 'POST', '/api/apply-chat/start');
    expect(start.email).toBe('new@test.example');
    expect(start.website).toBe('');
    expect(Number(start.started_at)).toBeGreaterThan(0);
    expect(bodyOf(fetchMock, 'POST', '/api/apply-chat/account')).toMatchObject({
      ticket: 't1',
      password: 'Sunflower-Kite-7391!',
      accept_terms: true,
    });
    const elsewhere = fetchMock.mock.calls.filter(([input]) => !String(input).includes('/apply-chat/account'));
    for (const [, init] of elsewhere) expect(String((init as RequestInit | undefined)?.body ?? '')).not.toContain('Sunflower');
    expect(screen.queryByText(/Sunflower/)).not.toBeInTheDocument();
  });

  it('answers with chips and typed text, never submitting from the chat', async () => {
    const fetchMock = mockRoutes({
      ...publicApi,
      [CHAT]: state(),
      [`POST ${CHAT}/message`]: (body: unknown) =>
        state({
          messages: [
            { role: 'you', text: (body as { text?: string; chip?: string }).text ?? '30', at: '2026-12-08T10:01:00Z' },
            { role: 'hira', text: 'So Notice period: 30 days. Is that right?', at: '2026-12-08T10:01:01Z' },
          ],
          proposed: {
            key: 'compensation.notice_period',
            chips: [
              { value: 'yes', label: "Yes, that's right" },
              { value: 'no', label: 'No' },
            ],
          },
        }),
      '/api/auth/csrf': { detail: 'ok' },
    });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'candidate');
    expect(await screen.findByText('What is your notice period?')).toBeInTheDocument();
    expect(screen.getByRole('log', { name: 'Conversation' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '30 days' }));
    await waitFor(() => expect(bodyOf(fetchMock, 'POST', `${CHAT}/message`)).toEqual({ chip: '30' }));
    expect(await screen.findByText('So Notice period: 30 days. Is that right?')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Your answer'), 'one month');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(bodyOf(fetchMock, 'POST', `${CHAT}/message`, 1)).toEqual({ text: 'one month' }));
    expect(callsTo(fetchMock, 'POST', `${CHAT}/submit`)).toHaveLength(0);
    expect(screen.getByRole('link', { name: 'Switch to the form' })).toHaveAttribute('href', `/jobs/${job.slug}/apply`);
    expect(screen.getByText(/Only you can see this conversation; it is deleted after 90 days/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('puts what the microphone heard into the box to edit before sending', async () => {
    class FakeSpeech {
      lang = '';
      interimResults = false;
      onresult: ((e: { results: { transcript: string }[][] }) => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      start() {
        this.onresult?.({ results: [[{ transcript: 'around six lakhs' }]] });
        this.onend?.();
      }
      stop() {}
    }
    vi.stubGlobal('webkitSpeechRecognition', FakeSpeech);
    const fetchMock = mockRoutes({ ...publicApi, [CHAT]: state({ language: 'hi' }), '/api/auth/csrf': { detail: 'ok' } });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'candidate');
    await userEvent.click(await screen.findByRole('button', { name: 'Speak your answer' }));
    expect(screen.getByLabelText('Your answer')).toHaveValue('around six lakhs');
    expect(callsTo(fetchMock, 'POST', `${CHAT}/message`)).toHaveLength(0); // nothing sent until the candidate presses Send
  });

  it('confirms the resume checklist and only submits from the review button with both boxes', async () => {
    const review = state({
      stage: 'review',
      asking: null,
      review: {
        sections: [
          { title: 'Compensation', items: [{ key: 'compensation.expected_ctc_lpa', label: 'Expected CTC (LPA)', value: '6.0 LPA' }] },
        ],
        terms_version: '2026-11',
      },
      messages: [{ role: 'hira', text: 'Here is your application.', at: '2026-12-08T10:00:00Z', card: 'review' }],
    });
    const fetchMock = mockRoutes({
      ...publicApi,
      [CHAT]: review,
      [`POST ${CHAT}/message`]: state({ messages: [{ role: 'hira', text: 'What CTC are you expecting?', at: 'x' }] }),
      [`POST ${CHAT}/submit`]: state({
        stage: 'submitted',
        asking: null,
        submitted: {
          application: 'a1',
          similar: [{ slug: 'data-engineer', title: 'Data Engineer', band_label: 'Strong match', location: 'Hyderabad' }],
        },
        messages: [{ role: 'hira', text: 'Your application is in.', at: 'y', card: 'submitted' }],
      }),
      '/api/auth/csrf': { detail: 'ok' },
    });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'candidate');
    const card = await screen.findByRole('region', { name: 'Review your application' });
    await userEvent.click(within(card).getByRole('button', { name: 'Submit application' }));
    expect(screen.getByText('Confirm that the information is true.')).toBeInTheDocument();
    expect(callsTo(fetchMock, 'POST', `${CHAT}/submit`)).toHaveLength(0);
    await userEvent.click(within(card).getByRole('checkbox', { name: /information is true/ }));
    await userEvent.click(within(card).getByRole('checkbox', { name: /I accept the/ }));
    await userEvent.click(within(card).getByRole('button', { name: 'Submit application' }));
    await waitFor(() => expect(bodyOf(fetchMock, 'POST', `${CHAT}/submit`)).toEqual({ info_true: true, accept_terms: true }));
    expect(await screen.findByRole('link', { name: /Data Engineer/ })).toHaveAttribute('href', '/jobs/data-engineer');
  });

  it('lets the candidate change a field from the review card', async () => {
    const fetchMock = mockRoutes({
      ...publicApi,
      [CHAT]: state({
        stage: 'review',
        asking: null,
        review: {
          sections: [
            { title: 'Compensation', items: [{ key: 'compensation.expected_ctc_lpa', label: 'Expected CTC (LPA)', value: '6.0 LPA' }] },
          ],
          terms_version: '2026-11',
        },
      }),
      [`POST ${CHAT}/message`]: state(),
      '/api/auth/csrf': { detail: 'ok' },
    });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'candidate');
    await userEvent.click(await screen.findByRole('button', { name: 'Change Expected CTC (LPA)' }));
    await waitFor(() =>
      expect(bodyOf(fetchMock, 'POST', `${CHAT}/message`)).toEqual({ action: 'edit', key: 'compensation.expected_ctc_lpa' }),
    );
  });

  it('shows the resume checklist and confirms it in one press', async () => {
    const fetchMock = mockRoutes({
      ...publicApi,
      [CHAT]: state({
        stage: 'checklist',
        asking: null,
        checklist: [{ key: 'education.college', label: 'College', value: 'Lakeview Institute' }],
      }),
      [`POST ${CHAT}/message`]: state(),
      '/api/auth/csrf': { detail: 'ok' },
    });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'candidate');
    const list = await screen.findByRole('region', { name: 'What I found on your resume' });
    expect(within(list).getByText('Lakeview Institute')).toBeInTheDocument();
    await userEvent.click(within(list).getByRole('button', { name: 'Confirm all' }));
    await waitFor(() => expect(bodyOf(fetchMock, 'POST', `${CHAT}/message`)).toEqual({ action: 'confirm_all' }));
  });

  it('tells staff that candidates apply from their own account', async () => {
    mockRoutes({ ...publicApi, '/api/notifications': { count: 0, next: null, previous: null, results: [], unread_count: 0 } });
    renderApp(`/jobs/${job.slug}/apply-chat`, 'recruiter');
    expect(await screen.findByText(/Candidates apply from their own account/)).toBeInTheDocument();
  });
});
