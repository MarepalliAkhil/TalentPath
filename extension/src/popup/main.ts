/** D-175, D-178: the popup: pairing, then Notifications, Actions, Messages, Leads (recruiters and HR) and Settings. */
import './popup.css';
import { ApiError, call, origin } from '../lib/api';
import { DEFAULT_SITE } from '../lib/config';
import type { Item } from '../lib/digest';
import type { Prefs } from '../lib/prefs';
import { openTab, readTarget, type OpenTarget } from '../lib/open';
import { micPermission } from '../lib/voice';
import { getSettings, getState, saveSettings, saveState, signOutLocally } from '../lib/storage';
import { clear, h } from './dom';
import {
  renderActions,
  renderCompose,
  renderLeads,
  renderNotifications,
  renderPair,
  renderSettings,
  renderTabs,
  renderThread,
  renderThreads,
  tabsFor,
  type ActionDef,
  type Lead,
  type ActionItem,
  type Recipient,
  type Section,
  type TabKey,
  type ThreadDetail,
  type ThreadSummary,
} from './views';

interface Summary {
  user: { name: string; role: string; role_label: string };
  counts: { unread: number; actions: number; messages: number };
  notifications: Item[];
  scopes: string[];
  preferences: Prefs;
}

const app = document.getElementById('app')!;
const live = document.getElementById('live')!;
// D-186: opened from a notification (or "Pop out"), this page runs in its own window at a conversation.
const opened = readTarget(location.search);
if (opened.windowed) document.body.classList.add('windowed');
let tab: TabKey = opened.thread ? 'messages' : (opened.tab ?? 'notifications');
let openThread = opened.thread ?? '';
// D-189: opened from a message pop-up (or its Reply button): the reply box is ready to type in.
let focusReply = opened.windowed && Boolean(opened.thread);
let shownCount = 0;
let summary: Summary | null = null;

function say(text: string) {
  live.textContent = text;
}

async function openSite(path: string) {
  const settings = await getSettings();
  await openTab(new URL(path.startsWith('/') ? path : '/', settings.siteUrl).toString());
}

/** D-186: keep the conversation open in its own window while you use other websites. */
async function popOut(target: OpenTarget) {
  await chrome.runtime.sendMessage({ type: 'open-window', target }).catch(() => undefined);
  if (!opened.windowed) window.close();
}

/** A different TalentPath address needs that one site's permission (asked only on this click). */
async function ensureHost(site: string): Promise<string> {
  let url: URL;
  try {
    url = new URL(site);
  } catch {
    throw new Error('Enter the TalentPath address, for example https://talentpath.example.');
  }
  const local = ['localhost', '127.0.0.1'].includes(url.hostname);
  if (url.protocol !== 'https:' && !(local && url.protocol === 'http:')) throw new Error('Use an https:// address.');
  if (url.origin !== new URL(DEFAULT_SITE).origin) {
    const granted = await chrome.permissions.request({ origins: [`${url.origin}/*`] });
    if (!granted) throw new Error(`The extension needs permission to reach ${url.host}.`);
  }
  return url.origin;
}

async function pair(site: string, name: string, code: string) {
  if (!/^\d{6}$/.test(code)) throw new Error('Enter the 6-digit code from your TalentPath profile.');
  const siteUrl = await ensureHost(site);
  await saveSettings({ siteUrl, deviceName: name });
  const answer = await call<{ token: string; user: Summary['user'] }>('/ext/pair', {
    method: 'POST',
    body: { code, name },
    token: null,
  });
  await saveState({ token: answer.token, user: answer.user, lastError: '', seen: [], failures: 0, since: null });
  await chrome.runtime.sendMessage({ type: 'paired' }).catch(() => undefined);
  say(`Connected as ${answer.user.name}.`);
  await render();
}

async function loadSummary() {
  summary = await call<Summary>('/ext/summary');
}

function counts(): Partial<Record<TabKey, number>> {
  if (!summary) return {};
  return { notifications: summary.counts.unread, actions: summary.counts.actions, messages: summary.counts.messages };
}

function header() {
  const user = summary?.user;
  return h(
    'header',
    { className: 'header' },
    h('img', { src: 'logo.png', alt: '', className: 'logo' }),
    h('div', {}, h('h1', {}, 'TalentPath'), user ? h('p', { className: 'muted' }, `${user.name} · ${user.role_label}`) : null),
    user && !opened.windowed
      ? h(
          'button',
          {
            type: 'button',
            className: 'link popout',
            title: 'Open TalentPath in its own window, so it stays open while you use other websites',
            onclick: () => void popOut(openThread ? { thread: openThread } : { tab: tab === 'leads' || tab === 'settings' ? 'notifications' : tab }),
          },
          'Pop out',
        )
      : null,
  );
}

async function panel(): Promise<HTMLElement> {
  if (tab === 'notifications') {
    return renderNotifications(
      summary?.notifications ?? [],
      {
      onOpen: (path, id) => {
        void call('/ext/notifications/read', { method: 'POST', body: { id } }).catch(() => undefined);
        void openSite(path);
      },
      onMarkAll: async () => {
        await call('/ext/notifications/read', { method: 'POST', body: { all: true } });
        say('All marked read.');
        await chrome.runtime.sendMessage({ type: 'refresh' }).catch(() => undefined);
        await render();
      },
      },
      summary?.preferences,
    );
  }
  if (tab === 'leads') {
    const data = await call<{ results: Lead[] }>('/ext/leads');
    return renderLeads(data.results, (path) => void openSite(path));
  }
  if (tab === 'actions') {
    const data = await call<{ sections: Section[] }>('/ext/actions');
    return renderActions(data.sections, {
      onOpen: (path) => void openSite(path),
      onAct: async (item: ActionItem, action: ActionDef, reason: string) => {
        const result = await call<{ detail: string }>(`/ext/actions/${item.kind}/${item.id}`, {
          method: 'POST',
          body: { action: action.key, confirm: true, reason },
        });
        say(result.detail);
        void chrome.runtime.sendMessage({ type: 'refresh' }).catch(() => undefined);
        return result.detail;
      },
    });
  }
  if (tab === 'messages') return messagesList();
  const settings = await getSettings();
  const prefs = await call<Prefs>('/ext/preferences');
  const state = await getState();
  const permission = await new Promise<string>((resolve) => {
    try {
      chrome.notifications.getPermissionLevel((level) => resolve(level));
    } catch {
      resolve('unknown');
    }
  });
  const diagnostics = {
    lastCheck: state.lastCheck,
    lastResult: state.lastResult,
    permission: String(permission),
    quietNow: Boolean(prefs.in_quiet_hours),
  };
  return renderSettings(settings, prefs, summary?.user ?? null, {
    onSave: async (patch) => {
      const saved = await call<Prefs>('/ext/preferences', { method: 'PUT', body: patch });
      await saveState({ prefs: saved });
      say('Settings saved.');
    },
    onTest: async () => {
      await call('/ext/test-notification', { method: 'POST' });
      await chrome.runtime.sendMessage({ type: 'refresh' }).catch(() => undefined);
    },
    onHelp: () => void openTab(chrome.runtime.getURL('help.html')),
    onSignOut: async () => {
      await call('/ext/signout', { method: 'POST' }).catch(() => undefined);
      await signOutLocally();
      await chrome.runtime.sendMessage({ type: 'signed-out' }).catch(() => undefined);
      say('Signed out. This browser is disconnected.');
      await render();
    },
  }, diagnostics);
}

async function messagesList(): Promise<HTMLElement> {
  const data = await call<{ results: ThreadSummary[]; can_start: boolean }>('/messages/threads');
  return renderThreads(data.results, {
    canStart: data.can_start,
    onOpen: (id) => void showThread(id),
    onNew: () => void showCompose(),
  });
}

async function templatesFor(query: string): Promise<{ key: string; label: string }[]> {
  try {
    return (await call<{ results: { key: string; label: string }[] }>(`/messages/templates?${query}`)).results;
  } catch {
    return [];
  }
}

async function showThread(id: string) {
  const target = document.getElementById('panel')!;
  const thread = await call<ThreadDetail>(`/messages/threads/${id}`);
  openThread = id;
  shownCount = thread.messages.length;
  clear(
    target,
    renderThread(thread, {
      templates: await templatesFor(`thread=${id}`),
      onDraft: async (template) => (await call<{ body: string }>('/messages/draft', { method: 'POST', body: { thread: id, template } })).body,
      onReply: async (body) => {
        await call(`/messages/threads/${id}`, { method: 'POST', body: { body } });
        say('Sent.');
        await showThread(id);
      },
      onBack: () => {
        openThread = '';
        void render();
      },
      onOpen: (path) => void openSite(path),
      ensureMic,
    }),
  );
}

/**
 * D-186: in the TalentPath window the open conversation refreshes every 20 seconds, so a reply shows up while
 * you work on other sites. It never refreshes while you are typing (the box has text or focus).
 */
export async function refreshThread(): Promise<boolean> {
  if (!opened.windowed || !openThread || document.hidden) return false;
  const box = document.querySelector<HTMLTextAreaElement>('#panel textarea');
  if (box && (box.value.trim() || document.activeElement === box)) return false;
  try {
    const thread = await call<ThreadDetail>(`/messages/threads/${openThread}`);
    if (thread.messages.length === shownCount) return false;
    await showThread(openThread);
    say('New message in this conversation.');
    return true;
  } catch {
    return false; // offline for a moment; the next refresh tries again
  }
}

/** D-184: popups cannot show the microphone prompt; the first time, open the permission page. */
async function ensureMic(): Promise<boolean> {
  if ((await micPermission()) === 'granted') return true;
  await openTab(chrome.runtime.getURL('mic.html'));
  return false;
}

async function showCompose() {
  const target = document.getElementById('panel')!;
  clear(
    target,
    renderCompose({
      search: async (q) => (await call<{ results: Recipient[] }>(`/messages/recipients?q=${encodeURIComponent(q)}`)).results,
      templates: (to) => templatesFor(`to=${encodeURIComponent(to)}`),
      draft: async (to, template) => (await call<{ body: string }>('/messages/draft', { method: 'POST', body: { to, template } })).body,
      send: async (to, body) => {
        const thread = await call<ThreadDetail>('/messages/threads', { method: 'POST', body: { to, body } });
        say('Sent.');
        await showThread(thread.id);
      },
      onBack: () => void render(),
      ensureMic,
    }),
  );
}

export async function render(): Promise<void> {
  const state = await getState();
  const settings = await getSettings();
  if (!state.token) {
    clear(app, header(), renderPair(settings, state.lastError, pair));
    return;
  }
  // D-187: never a blank popup. Show something at once; the free server can take up to a minute to wake.
  if (!app.firstChild) {
    const note = h('p', { className: 'muted', role: 'status' }, 'Loading…');
    clear(app, header(), note);
    setTimeout(() => {
      if (note.isConnected) note.textContent = 'TalentPath’s server is waking up. This can take up to a minute the first time.';
    }, 4000);
  }
  try {
    await loadSummary();
    if (tab === 'leads' && !summary?.scopes.includes('leads')) tab = 'notifications';
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return render();
    clear(app, header(), h('p', { className: 'note error', role: 'alert' }, e instanceof Error ? e.message : 'Could not load.'));
    return;
  }
  const body = h('div', { id: 'panel', role: 'tabpanel', 'aria-labelledby': `tab-${tab}`, tabindex: 0, className: 'panel' }, h('p', { className: 'muted' }, 'Loading…'));
  clear(
    app,
    header(),
    renderTabs(
      tab,
      counts(),
      (next) => {
        tab = next;
        openThread = '';
        void render().then(() => document.getElementById(`tab-${next}`)?.focus());
      },
      tabsFor(summary?.scopes ?? []),
    ),
    body,
  );
  try {
    clear(body, await panel());
    if (openThread) await showThread(openThread);
    if (focusReply) {
      focusReply = false;
      document.querySelector<HTMLTextAreaElement>('#panel textarea')?.focus();
    }
  } catch (e) {
    clear(body, h('p', { className: 'note error', role: 'alert' }, e instanceof Error ? e.message : 'Could not load.'));
  }
}

if (opened.windowed) setInterval(() => void refreshThread(), 20_000);

void chrome.runtime.sendMessage({ type: 'refresh' }).catch(() => undefined);
void render();
// Shown once so people know where the data goes.
void getSettings().then((s) => (document.title = `TalentPath · ${origin(s.siteUrl).replace(/^https?:\/\//, '')}`));
