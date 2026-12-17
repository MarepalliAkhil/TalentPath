import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_PREFS, type Prefs } from '../src/lib/prefs';

/**
 * D-182: the background worker end to end with a fake chrome: the first check after pairing does not flood
 * old items, new items show once, alarms run every minute while the browser is in use and every 5 minutes
 * otherwise, quiet hours hold all but essential items, and each check leaves a diagnostics line.
 */
type Store = Record<string, unknown>;

function fakeChrome(focused = true) {
  const store: Store = {};
  const alarms = new Map<string, { periodInMinutes?: number }>();
  const shown: { id: string; options: { title: string; iconUrl: string } }[] = [];
  const listeners = () => ({ addListener: vi.fn() });
  const chromeFake = {
    storage: {
      local: {
        get: vi.fn(async (key: string) => ({ [key]: store[key] })),
        set: vi.fn(async (items: Store) => Object.assign(store, items)),
      },
    },
    alarms: {
      get: vi.fn(async (name: string) => (alarms.has(name) ? { name, ...alarms.get(name) } : undefined)),
      clear: vi.fn(async (name: string) => alarms.delete(name)),
      create: vi.fn(async (name: string, info: { periodInMinutes?: number }) => void alarms.set(name, info)),
      onAlarm: listeners(),
    },
    action: { setBadgeText: vi.fn(async () => undefined), setBadgeBackgroundColor: vi.fn(async () => undefined), setTitle: vi.fn(async () => undefined) },
    notifications: {
      create: vi.fn(async (id: string, options: { title: string; iconUrl: string }) => void shown.push({ id, options })),
      clear: vi.fn(),
      onClicked: listeners(),
      onButtonClicked: listeners(),
    },
    contextMenus: { removeAll: vi.fn(async () => undefined), create: vi.fn(), onClicked: listeners() },
    runtime: { getURL: (p: string) => `chrome-extension://abc/${p}`, onInstalled: listeners(), onStartup: listeners(), onMessage: listeners() },
    windows: {
      getLastFocused: vi.fn(async () => ({ focused })),
      onFocusChanged: listeners(),
      onRemoved: listeners(),
      WINDOW_ID_NONE: -1,
      create: vi.fn(async (_info: { url: string; type: string }) => ({ id: 7 })),
      get: vi.fn(async (id: number) => {
        if (id !== 7) throw new Error('No window with id');
        return { id, tabs: [{ id: 70 }] };
      }),
      update: vi.fn(async () => undefined),
    },
    tabs: { create: vi.fn(), update: vi.fn(async () => undefined) },
  };
  vi.stubGlobal('chrome', chromeFake);
  return { store, alarms, shown, chromeFake };
}

const item = (id: string, minutesAgo: number, extra: Record<string, unknown> = {}) => ({
  id,
  kind: 'new_application',
  title: `Item ${id}`,
  body: '',
  link: '/recruiter',
  read: false,
  created_at: new Date(Date.now() - minutesAgo * 60_000).toISOString(),
  group: 'applications',
  essential: false,
  ...extra,
});

function serve(notifications: unknown[], prefs: Partial<Prefs> = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      new Response(
        JSON.stringify({
          user: { name: 'Meera', role: 'recruiter', role_label: 'Recruiter' },
          counts: { unread: notifications.length, actions: 0, messages: 0 },
          badge: notifications.length,
          notifications,
          scopes: ['notifications', 'actions', 'messages', 'leads'],
          preferences: { ...DEFAULT_PREFS, ...prefs },
          device: { renew_due: false },
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      ),
    ),
  );
}

async function loadWorker() {
  vi.resetModules();
  return import('../src/background');
}

let env: ReturnType<typeof fakeChrome>;
beforeEach(() => {
  env = fakeChrome();
  env.store.settings = { siteUrl: 'https://talentpath-akhil.vercel.app', deviceName: 'Chrome' };
  env.store.state = { token: 'tpx_test', since: null, seen: [] };
});
afterEach(() => vi.unstubAllGlobals());

describe('background worker', () => {
  it('does not flood old items on the first check, then shows each new item once', async () => {
    const { poll } = await loadWorker();
    serve([item('old1', 60), item('old2', 30)]);
    await poll();
    expect(env.shown).toEqual([]); // history, not news
    const state = env.store.state as { since: string; lastResult: string; lastCheck: string };
    expect(state.since).toBeTruthy();
    expect(state.lastResult).toBe('OK: 0 new, 0 shown');
    serve([item('new1', -1), item('old1', 60), item('old2', 30)]);
    await poll();
    expect(env.shown.map((s) => s.options.title)).toEqual(['Item new1']);
    expect(env.shown[0].options.iconUrl).toBe('chrome-extension://abc/icons/icon-128.png');
    await poll(); // the same items again
    expect(env.shown).toHaveLength(1);
    expect((env.store.state as { lastCheck: string }).lastCheck).toBeTruthy();
  });

  it('checks every 30 seconds in the browser and still every minute while you use another app (D-189)', async () => {
    const { poll } = await loadWorker();
    serve([]);
    await poll();
    expect(env.alarms.get('talentpath-poll')?.periodInMinutes).toBe(0.5);
    env.chromeFake.windows.getLastFocused.mockResolvedValue({ focused: false });
    await poll();
    expect(env.alarms.get('talentpath-poll')?.periodInMinutes).toBe(1);
  });

  it('shows a new message on screen until clicked, with Reply, and Reply opens that conversation (D-189)', async () => {
    const { poll } = await loadWorker();
    serve([]);
    await poll(); // baseline
    serve([item('msg1', -1, { kind: 'thread_message', group: 'messages', title: 'New message from Asha', body: 'Can we talk?', link: '/messages/t-9' })]);
    await poll();
    const created = env.chromeFake.notifications.create.mock.calls.at(-1) as unknown as [string, Record<string, unknown>];
    expect(created[1]).toMatchObject({ title: 'New message from Asha', message: 'Can we talk?', requireInteraction: true, buttons: [{ title: 'Reply' }] });
    const reply = env.chromeFake.notifications.onButtonClicked.addListener.mock.calls[0][0] as (id: string, index: number) => void;
    reply(created[0], 0);
    await vi.waitFor(() => expect(env.chromeFake.windows.create).toHaveBeenCalledTimes(1));
    expect((env.chromeFake.windows.create.mock.calls[0][0] as { url: string }).url).toBe('chrome-extension://abc/popup.html?window=1&thread=t-9');
  });

  it('stops polling when signed out and records why', async () => {
    const { poll } = await loadWorker();
    env.alarms.set('talentpath-poll', { periodInMinutes: 1 });
    env.store.state = { token: null };
    await poll();
    expect(env.alarms.has('talentpath-poll')).toBe(false);
    expect((env.store.state as { lastResult: string }).lastResult).toBe('Not connected');
  });

  it('in quiet hours shows only essential items, in the person’s time zone', async () => {
    const { poll } = await loadWorker();
    const allDay = { quiet_enabled: true, quiet_start: '00:00', quiet_end: '23:59', time_zone: 'Asia/Kolkata' };
    serve([], allDay);
    await poll();
    serve([item('a', -1), item('test', -1, { kind: 'test_notification', group: 'system', essential: true, title: 'Test notification' })], allDay);
    await poll();
    expect(env.shown.map((s) => s.options.title)).toEqual(['Test notification']);
    expect((env.store.state as { lastResult: string }).lastResult).toMatch(/^OK: 2 new, 1 shown/);
  });

  it('notes when the server cannot be reached and backs off to 5 minutes', async () => {
    const { poll } = await loadWorker();
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))));
    await poll();
    expect(env.alarms.get('talentpath-poll')?.periodInMinutes).toBe(5);
    expect((env.store.state as { lastResult: string }).lastResult).toContain('Could not reach TalentPath');
  });

  it('opens the extension at the conversation when a message pop-up is clicked, and reuses its window (D-186)', async () => {
    await loadWorker();
    env.store.state = { ...(env.store.state as object), links: { n1: '/messages/0b9e2c1a-1111-4c3d-9a2b-123456789abc', n2: '/recruiter' } };
    const click = env.chromeFake.notifications.onClicked.addListener.mock.calls[0][0] as (id: string) => void;
    click('n1');
    await vi.waitFor(() => expect(env.chromeFake.windows.create).toHaveBeenCalledTimes(1));
    const opened = env.chromeFake.windows.create.mock.calls[0][0] as { url: string; type: string };
    expect(opened.type).toBe('popup');
    expect(opened.url).toBe('chrome-extension://abc/popup.html?window=1&thread=0b9e2c1a-1111-4c3d-9a2b-123456789abc');
    expect(env.chromeFake.notifications.clear).toHaveBeenCalledWith('n1');
    expect(env.chromeFake.tabs.create).not.toHaveBeenCalled(); // the extension opens, not a site tab
    await vi.waitFor(() => expect((env.store.state as { convWindow: number }).convWindow).toBe(7));

    click('n2'); // not a message: the same window, at the notifications list
    await vi.waitFor(() => expect(env.chromeFake.tabs.update).toHaveBeenCalledTimes(1));
    expect(env.chromeFake.tabs.update).toHaveBeenCalledWith(70, { url: 'chrome-extension://abc/popup.html?window=1&tab=notifications' });
    expect(env.chromeFake.windows.update).toHaveBeenCalledWith(7, { focused: true, drawAttention: true });
    expect(env.chromeFake.windows.create).toHaveBeenCalledTimes(1);
  });

  it('opens a new window when the old one was closed, and accepts "Pop out" only with a valid target', async () => {
    await loadWorker();
    env.store.state = { ...(env.store.state as object), convWindow: 3 }; // closed meanwhile
    const onMessage = env.chromeFake.runtime.onMessage.addListener.mock.calls[0][0] as (
      m: unknown,
      s: unknown,
      reply: (v: unknown) => void,
    ) => boolean;
    const reply = vi.fn();
    expect(onMessage({ type: 'open-window', target: { thread: '../../evil', tab: 'leads' } }, {}, reply)).toBe(true);
    await vi.waitFor(() => expect(reply).toHaveBeenCalledWith({ ok: true }));
    expect((env.chromeFake.windows.create.mock.calls[0][0] as { url: string }).url).toBe('chrome-extension://abc/popup.html?window=1');
    expect((env.store.state as { convWindow: number }).convWindow).toBe(7);
  });
});
