import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useRef, useState } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { LiveToasts } from '@/components/LiveToasts';
import { VoiceButton } from '@/components/VoiceButton';
import { Composer } from '@/components/messages/Composer';
import { pushToast } from '@/lib/toasts';
import { page, signedInApi } from './fixtures';
import { axeViolations, renderApp, renderWith } from './utils';

/** D-182 to D-185: live toasts, the dashboard extension card, voice typing, the composer and translation. */
type Handler = (body: Record<string, unknown> | null, search: string) => unknown;

function route(routes: Record<string, unknown>) {
  const calls: { method: string; path: string; search: string; body: Record<string, unknown> | null }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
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
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// ---------------------------------------------------------------- toasts
class FakeSocket {
  static last: FakeSocket | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.last = this;
  }
  close() {}
}

describe('live toasts', () => {
  it('pops up a toast when a notification arrives over the WebSocket, but not one held by quiet hours', async () => {
    vi.stubGlobal('WebSocket', FakeSocket);
    route({ ...signedInApi, 'POST /api/realtime/ticket': { ticket: 't1' } });
    renderApp('/recruiter', 'recruiter');
    await waitFor(() => expect(FakeSocket.last?.url).toContain('ticket=t1'));
    act(() =>
      FakeSocket.last!.onmessage!({
        data: JSON.stringify({
          id: 'n1',
          title: 'New application',
          kind: 'new_application',
          body: 'Data Analyst',
          link: '/recruiter/jobs',
          held: false,
        }),
      }),
    );
    const region = screen.getByRole('list', { name: 'New notifications' });
    expect(region).toHaveAttribute('aria-live', 'polite');
    expect(await within(region).findByText('New application')).toBeInTheDocument();
    act(() => FakeSocket.last!.onmessage!({ data: JSON.stringify({ id: 'n2', title: 'Quiet one', kind: 'new_application', held: true }) }));
    expect(within(region).queryByText('Quiet one')).not.toBeInTheDocument();
  });

  it('stacks at most three, hides after 6 seconds unless hovered, and opens the item', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderWith(
      <MemoryRouter>
        <main>
          <LiveToasts />
        </main>
      </MemoryRouter>,
    );
    act(() => {
      for (const n of [1, 2, 3, 4]) pushToast({ id: `t${n}`, title: `Toast ${n}`, body: '', link: '/notifications', kind: 'x' });
    });
    expect(screen.getAllByTestId('live-toast')).toHaveLength(3);
    expect(screen.queryByText('Toast 1')).not.toBeInTheDocument(); // the oldest went first
    fireEvent.mouseEnter(screen.getByText('Toast 2').closest('li')!);
    act(() => void vi.advanceTimersByTime(7_000));
    expect(screen.getByText('Toast 2')).toBeInTheDocument(); // paused while hovered
    expect(screen.queryByText('Toast 3')).not.toBeInTheDocument();
    fireEvent.mouseLeave(screen.getByText('Toast 2').closest('li')!);
    act(() => void vi.advanceTimersByTime(6_500));
    expect(screen.queryAllByTestId('live-toast')).toHaveLength(0);
    expect(await axeViolations()).toEqual([]);
  });
});

// ---------------------------------------------------------------- dashboard card
const PROFILE = {
  id: 'u1',
  email: 'recruiter@demo.example',
  full_name: 'Asha Verma',
  role: 'recruiter',
  role_label: 'Recruiter',
  dashboard: '/recruiter',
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
};
const download = { version: '1.2.0', file: '/downloads/talentpath-extension.zip', bytes: 37321, id: 'aoolfchmeacbkhbhdhdoloidjamkmhol' };

describe('extension card on dashboards', () => {
  for (const [role, path] of [
    ['recruiter', '/recruiter'],
    ['hr', '/hr'],
    ['manager', '/manager'],
    ['employee', '/employee'],
    ['admin', '/admin'],
  ] as const) {
    it(`shows for ${role} with download, how to install and a pairing code`, async () => {
      route({ ...signedInApi, '/api/ext/card': { dismissed: false, devices: [] }, '/downloads/talentpath-extension.json': download });
      renderApp(path, role);
      const card = await screen.findByTestId('extension-card');
      expect(within(card).getByRole('heading', { name: 'TalentPath for your browser' })).toBeInTheDocument();
      expect(within(card).getAllByRole('listitem')).toHaveLength(3);
      expect(await within(card).findByRole('link', { name: /Download extension/ })).toHaveAttribute(
        'href',
        '/downloads/talentpath-extension.zip',
      );
      expect(within(card).getByRole('link', { name: 'Get pairing code' })).toHaveAttribute('href', '/profile?pair=1#connected-devices');
      await userEvent.click(within(card).getByRole('button', { name: 'How to install' }));
      const dialog = await screen.findByRole('dialog', { name: 'Install the TalentPath extension' });
      expect(within(dialog).getAllByRole('listitem')).toHaveLength(4);
    });
  }

  it('is never shown to candidates', async () => {
    const calls = route({ ...signedInApi, '/api/ext/card': { dismissed: false, devices: [] } });
    renderApp('/candidate', 'candidate');
    await screen.findByTestId('dashboard');
    expect(screen.queryByTestId('extension-card')).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/ext/card')).toBe(false);
  });

  it('says when a browser is connected, offers Manage, and can be dismissed', async () => {
    const calls = route({
      ...signedInApi,
      '/api/ext/card': {
        dismissed: false,
        devices: [{ name: 'Chrome on my laptop', browser: 'Chrome 131 on Windows', last_used_at: '2026-12-16T09:00:00Z' }],
      },
      'PUT /api/ext/card': { dismissed: true, devices: [] },
      '/downloads/talentpath-extension.json': download,
    });
    renderApp('/recruiter', 'recruiter');
    const card = await screen.findByTestId('extension-card');
    expect(within(card).getByTestId('extension-connected')).toHaveTextContent('Connected: Chrome on my laptop (Chrome 131 on Windows)');
    expect(within(card).getByRole('link', { name: 'Manage' })).toHaveAttribute('href', '/profile#connected-devices');
    expect(within(card).queryByRole('button', { name: 'How to install' })).not.toBeInTheDocument();
    // D-188: the logo is the inline mark (no image file that can fail), and updating is one click.
    expect(card.querySelector('img')).toBeNull();
    expect(card.querySelector('svg rect.fill-lime')).not.toBeNull();
    expect(await within(card).findByRole('link', { name: /Latest version \(1\.2\.0\)/ })).toHaveAttribute(
      'href',
      '/downloads/talentpath-extension.zip',
    );
    expect(within(card).getByText(/Alt\+Shift\+K/)).toBeInTheDocument();
    await userEvent.click(within(card).getByRole('button', { name: 'Dismiss the browser extension card' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ dismissed: true }));
    await waitFor(() => expect(screen.queryByTestId('extension-card')).not.toBeInTheDocument());
  });

  it('"Get pairing code" lands on Connected devices, highlights it and shows a fresh code', async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const calls = route({
      ...signedInApi,
      '/api/profile': PROFILE,
      '/api/ext/devices': { results: [], max_devices: 10 },
      'POST /api/ext/devices/pair-code': { code: '482913', expires_at: '2026-12-17T10:05:00Z' },
    });
    renderApp('/profile?pair=1#connected-devices', 'recruiter');
    expect(await screen.findByTestId('pair-code')).toHaveTextContent('482913');
    expect(screen.getByTestId('connected-devices')).toHaveAttribute('data-highlight', 'true');
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    expect(calls.filter((c) => c.method === 'POST' && c.path === '/api/ext/devices/pair-code')).toHaveLength(1);
  });
});

// ---------------------------------------------------------------- voice typing
class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = '';
  interimResults = false;
  continuous = false;
  onresult: ((event: unknown) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  started = false;
  constructor() {
    FakeRecognition.last = this;
  }
  start() {
    this.started = true;
  }
  stop() {
    this.onend?.();
  }
}

function hear(parts: { text: string; final: boolean }[]) {
  const results = parts.map((p) => Object.assign([{ transcript: p.text }], { isFinal: p.final }));
  act(() => FakeRecognition.last!.onresult!({ resultIndex: 0, results }));
}

function VoiceHarness({ start = 'Hello world' }: { start?: string }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [value, setValue] = useState(start);
  return (
    <main>
      <label htmlFor="box">Box</label>
      <textarea id="box" ref={ref} value={value} onChange={(e) => setValue(e.target.value)} />
      <VoiceButton target={ref} value={value} onChange={setValue} />
    </main>
  );
}

describe('voice typing', () => {
  beforeEach(() => {
    FakeRecognition.last = null;
  });

  it('is hidden with a tooltip where the browser has no speech recognition', () => {
    renderWith(<VoiceHarness />);
    expect(screen.queryByRole('button', { name: /voice/i })).not.toBeInTheDocument();
    expect(screen.getByTestId('voice-unsupported')).toHaveAttribute('title', expect.stringContaining('Chrome or Edge'));
  });

  it('starts, shows Listening..., inserts interim text at the cursor and stops', async () => {
    vi.stubGlobal('webkitSpeechRecognition', FakeRecognition);
    renderWith(<VoiceHarness />);
    const box = screen.getByLabelText('Box') as HTMLTextAreaElement;
    box.setSelectionRange(5, 5); // after "Hello"
    await userEvent.selectOptions(screen.getByLabelText('Voice typing language'), 'te-IN');
    await userEvent.click(screen.getByRole('button', { name: /Voice/ }));
    expect(FakeRecognition.last!.lang).toBe('te-IN');
    expect(FakeRecognition.last!.interimResults).toBe(true);
    expect(screen.getByRole('status')).toHaveTextContent('Listening...');
    expect(screen.getByText(/may process the audio online/)).toBeInTheDocument();
    hear([{ text: 'there', final: false }]);
    expect(box.value).toBe('Hello there world');
    hear([{ text: 'there my friend', final: true }]);
    expect(box.value).toBe('Hello there my friend world');
    await userEvent.click(screen.getByRole('button', { name: /Stop/ }));
    expect(screen.queryByText('Listening...')).not.toBeInTheDocument();
    expect(box.value).toBe('Hello there my friend world'); // still editable text, never audio
  });

  it('explains a denied microphone', async () => {
    vi.stubGlobal('SpeechRecognition', FakeRecognition);
    renderWith(<VoiceHarness />);
    await userEvent.click(screen.getByRole('button', { name: /Voice/ }));
    act(() => FakeRecognition.last!.onerror!({ error: 'not-allowed' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Microphone permission was denied');
  });
});

// ---------------------------------------------------------------- composer, rewrites and translation
function ComposerHarness({ start = '' }: { start?: string }) {
  const [value, setValue] = useState(start);
  return (
    <main>
      <Composer label="Your reply" value={value} onChange={setValue} target={{ thread: 't1' }} staff />
    </main>
  );
}

describe('composer', () => {
  it('drafts with HIRA, highlights the gaps and offers quick rewrites', async () => {
    const calls = route({
      '/api/messages/templates': {
        results: [{ key: 'interview_reschedule', label: 'Interview reschedule', purpose: 'Move the interview.' }],
      },
      'POST /api/messages/draft': {
        body: 'Hi Asha,\n\nWe need to move your interview to [confirm new interview time].\n\nBest regards,\nMeera',
        subject: 'New time for your Data Analyst interview',
        template: 'interview_reschedule',
        intent: '',
        ai_generated: false,
        placeholders: ['[confirm new interview time]'],
        sent: false,
      },
      'POST /api/messages/rewrite': {
        body: 'Dear Asha,\n\nWe need to move your interview to [confirm new interview time].\n\nKind regards,\nMeera',
        ai_generated: false,
        sent: false,
      },
      '/api/messages/translate': { available: false, reason: 'Translation needs the AI provider to be on.', languages: [] },
    });
    renderWith(<ComposerHarness />);
    await userEvent.selectOptions(await screen.findByLabelText('Template'), 'interview_reschedule');
    expect(screen.getByText('Move the interview.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Draft with HIRA' }));
    const box = (await screen.findByLabelText('Your reply')) as HTMLTextAreaElement;
    await waitFor(() => expect(box.value).toContain('[confirm new interview time]'));
    expect(screen.getByTestId('draft-gaps')).toHaveTextContent('Fill these in before you send: [confirm new interview time]');
    await userEvent.click(screen.getByRole('button', { name: 'More formal' }));
    await waitFor(() => expect(box.value.startsWith('Dear Asha')).toBe(true));
    expect(calls.find((c) => c.path === '/api/messages/rewrite')?.body).toMatchObject({ thread: 't1', style: 'formal' });
    expect(screen.getByTestId('translate-unavailable')).toHaveAttribute('title', 'Translation needs the AI provider to be on.');
    expect(screen.queryByRole('button', { name: 'Translate' })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/messages/threads/t1' && c.method === 'POST')).toBe(false); // nothing sent
    expect(await axeViolations()).toEqual([]);
  });

  it('translates side by side and can use both, original first', async () => {
    const calls = route({
      '/api/messages/templates': { results: [] },
      '/api/messages/translate': {
        available: true,
        reason: '',
        languages: [
          { code: 'en', label: 'English' },
          { code: 'hi', label: 'Hindi' },
          { code: 'te', label: 'Telugu' },
        ],
      },
      'POST /api/messages/translate': { text: 'नमस्ते, आपका इंटरव्यू 19 Dec को है', language: 'Hindi', target: 'hi' },
    });
    renderWith(<ComposerHarness start="Hello, your interview is on 19 Dec" />);
    await userEvent.click(await screen.findByRole('button', { name: 'Translate' }));
    const panel = await screen.findByTestId('translation');
    expect(within(panel).getByText('Hello, your interview is on 19 Dec')).toBeInTheDocument();
    expect(within(panel).getByText('नमस्ते, आपका इंटरव्यू 19 Dec को है')).toBeInTheDocument();
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/messages/translate')?.body).toMatchObject({
      target: 'hi',
      thread: 't1',
    });
    await userEvent.click(within(panel).getByRole('button', { name: 'Send both (original first)' }));
    expect((screen.getByLabelText('Your reply') as HTMLTextAreaElement).value).toBe(
      'Hello, your interview is on 19 Dec\n\nनमस्ते, आपका इंटरव्यू 19 Dec को है',
    );
  });

  it('offers Translate to English on an incoming Telugu message, keeping the original', async () => {
    route({
      ...signedInApi,
      '/api/notifications': { ...page([]), unread_count: 0 },
      '/api/messages/threads': { results: [], unread: 0, can_start: true },
      '/api/messages/templates': { results: [] },
      '/api/messages/translate': { available: true, reason: '', languages: [{ code: 'en', label: 'English' }] },
      'POST /api/messages/translate': { text: 'I can come on Monday at 11.', language: 'English', target: 'en' },
      '/api/messages/threads/t1': {
        id: 't1',
        kind: 'candidate',
        subject: 'Your application',
        with: 'Asha Rao',
        job: null,
        application_id: null,
        reference: '',
        last_message_at: null,
        preview: '',
        last_from: '',
        unread: false,
        link: '/messages/t1',
        reply_by_email: false,
        audit_view: false,
        can_reply: true,
        email_warning: '',
        messages: [
          {
            id: 'm1',
            author: 'Asha Rao',
            mine: false,
            body: 'నేను సోమవారం 11 గంటలకు రాగలను',
            channel: 'web',
            direction: 'incoming',
            status: 'in_app',
            status_label: '',
            attachments: [],
            original: '',
            created_at: '2026-12-16T09:00:00Z',
          },
        ],
      },
    });
    renderApp('/messages/t1', 'recruiter');
    await userEvent.click(await screen.findByRole('button', { name: 'Translate to English' }));
    expect(await screen.findByText('I can come on Monday at 11.')).toBeInTheDocument();
    expect(screen.getByText('నేను సోమవారం 11 గంటలకు రాగలను')).toBeInTheDocument();
  });
});
