import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * D-186: the popup page as the TalentPath window (opened from a notification): it shows that conversation,
 * has no "Pop out", refreshes when a reply arrives and never while you type. In the toolbar popup, "Pop out"
 * asks the worker for the window and closes the popup.
 */
const THREAD = 't-1';
let messages: { id: string; author: string; mine: boolean; body: string; status_label: string; created_at: string }[];

function detail() {
  return {
    id: THREAD,
    subject: 'Interview time',
    with: 'Asha',
    preview: '',
    last_from: '',
    unread: false,
    last_message_at: null,
    link: `/messages/${THREAD}`,
    messages,
    can_reply: true,
  };
}

function setup(search: string) {
  document.body.className = '';
  document.body.innerHTML = '<main id="app" class="app"></main><p id="live"></p>';
  window.history.replaceState({}, '', `/popup.html${search}`);
  const store: Record<string, unknown> = {
    settings: { siteUrl: 'https://talentpath-akhil.vercel.app', deviceName: 'Chrome' },
    state: { token: 'tpx_test' },
  };
  const sendMessage = vi.fn(async () => ({ ok: true }));
  vi.stubGlobal('chrome', {
    storage: {
      local: {
        get: vi.fn(async (key: string) => ({ [key]: store[key] })),
        set: vi.fn(async (items: Record<string, unknown>) => Object.assign(store, items)),
      },
    },
    runtime: { sendMessage, getURL: (p: string) => `chrome-extension://abc/${p}` },
    permissions: { contains: vi.fn(async () => true) },
  });
  const fetchMock = vi.fn(async (url: string) => {
    const path = new URL(url).pathname;
    const body =
      path === '/api/ext/summary'
        ? {
            user: { name: 'Meera', role: 'recruiter', role_label: 'Recruiter' },
            counts: { unread: 1, actions: 0, messages: 1 },
            notifications: [],
            scopes: ['notifications', 'actions', 'messages'],
            preferences: {},
          }
        : path === `/api/messages/threads/${THREAD}`
          ? detail()
          : path.startsWith('/api/messages/templates')
            ? { results: [] }
            : { results: [], can_start: true };
    return new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  const close = vi.spyOn(window, 'close').mockImplementation(() => undefined);
  return { sendMessage, fetchMock, close };
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.resetModules();
  messages = [
    { id: 'm1', author: 'Asha', mine: false, body: 'Can we move the interview?', status_label: '', created_at: '2026-12-17T09:00:00Z' },
  ];
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the TalentPath window', () => {
  it('opens at the conversation, refreshes when a reply arrives and never while typing', async () => {
    setup(`?window=1&thread=${THREAD}`);
    const main = await import('../src/popup/main');
    await vi.waitFor(() => expect(document.body.textContent).toContain('Can we move the interview?'));
    await vi.waitFor(() => expect(document.activeElement).toBe(document.querySelector('#panel textarea'))); // ready to reply
    expect(document.body.classList.contains('windowed')).toBe(true);
    expect(Array.from(document.querySelectorAll('button')).some((b) => b.textContent === 'Pop out')).toBe(false);
    expect(await main.refreshThread()).toBe(false); // nothing new

    messages = [
      ...messages,
      { id: 'm2', author: 'Asha', mine: false, body: 'Thursday works too.', status_label: '', created_at: '2026-12-17T09:05:00Z' },
    ];
    const box = document.querySelector<HTMLTextAreaElement>('#panel textarea')!;
    box.value = 'Half-typed reply';
    expect(await main.refreshThread()).toBe(false); // never while typing
    expect(document.body.textContent).not.toContain('Thursday works too.');
    expect(box.value).toBe('Half-typed reply');

    box.value = '';
    box.blur(); // D-189: the window opened with the reply box focused; refreshing waits until you leave it
    expect(await main.refreshThread()).toBe(true);
    expect(document.body.textContent).toContain('Thursday works too.');
    expect(document.getElementById('live')!.textContent).toBe('New message in this conversation.');
  });

  it('"Pop out" in the toolbar popup opens the window at the same place and closes the popup', async () => {
    const { sendMessage, close } = setup('');
    await import('../src/popup/main');
    const popOut = await vi.waitFor(() => {
      const b = Array.from(document.querySelectorAll('button')).find((x) => x.textContent === 'Pop out');
      if (!b) throw new Error('not yet');
      return b;
    });
    expect(document.body.classList.contains('windowed')).toBe(false);
    popOut.click();
    await vi.waitFor(() => expect(sendMessage).toHaveBeenCalledWith({ type: 'open-window', target: { tab: 'notifications' } }));
    await vi.waitFor(() => expect(close).toHaveBeenCalled());
  });
});

describe('the popup while the server wakes up (D-187)', () => {
  it('shows a loading note at once and explains a slow start, never a blank popup', async () => {
    setup('');
    let answer: (r: Response) => void = () => undefined;
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))),
    );
    await import('../src/popup/main');
    await vi.waitFor(() => expect(document.querySelector('[role="status"]')?.textContent).toBe('Loading…'));
    expect(document.querySelector('h1')?.textContent).toBe('TalentPath');
    await vi.advanceTimersByTimeAsync(4500);
    expect(document.body.textContent).toContain('server is waking up');
    answer(new Response(JSON.stringify({ detail: 'x' }), { status: 500, headers: { 'content-type': 'application/json' } }));
    await vi.waitFor(() => expect(document.querySelector('[role="alert"]')).not.toBeNull());
  });
});
