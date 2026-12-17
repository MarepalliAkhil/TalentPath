/**
 * D-175, D-178: the background service worker.
 *
 * - Fetches the small GET /api/ext/summary every minute while the browser is in use (a window has
 *   focus), every 5 minutes when it is idle or the server cannot be reached, and stops when signed
 *   out. A WebSocket is not used: Manifest V3 workers are stopped when idle.
 * - Shows the unread count on the toolbar badge (also during quiet hours).
 * - Shows desktop notifications for new items, grouped by type ("3 new applications"), each opening
 *   the right page; quiet hours, the Morning summary and the notification types come from the
 *   person's settings on the server.
 * - Renews its device token in the token's last 14 days (POST /api/ext/renew).
 * - Adds "Save page to TalentPath as a sourcing lead" to the right-click menu for recruiters and HR.
 *   Only the address and the title are taken; the page is never read.
 *
 * D-182 (notifications that did not appear): quiet hours were on by default (21:00 to 08:00 India
 * time), so every evening item was held; they are now off until switched on. The first check after
 * pairing no longer floods old items (a "since" time), icons use absolute extension URLs, and each
 * check records a diagnostics line (time, result) for the Settings tab.
 */
import { call } from './lib/api';
import { badgeCount, badgeLabel, badgeText, type Counts } from './lib/badge';
import { BRAND } from './lib/config';
import { ACTIVE_MINUTES, baseline, newItems, nextInterval, plan, remember, type Item, type Notice } from './lib/digest';
import type { Prefs } from './lib/prefs';
import { openWindow, readTarget, targetFor, type OpenTarget } from './lib/open';
import { getState, saveState } from './lib/storage';

interface Summary {
  user: { name: string; role: string; role_label: string };
  counts: Counts;
  badge: number;
  notifications: Item[];
  scopes: string[];
  preferences: Prefs;
  device?: { renew_due: boolean };
}

const ALARM = 'talentpath-poll';
const MENU = 'talentpath-save-lead';

/** The browser is "in use" while one of its windows has focus (no extra permission needed). */
export async function browserActive(): Promise<boolean> {
  try {
    const win = await chrome.windows.getLastFocused();
    return Boolean(win?.focused);
  } catch {
    return false;
  }
}

async function schedule(minutes: number) {
  const current = await chrome.alarms.get(ALARM);
  if (!current || current.periodInMinutes !== minutes) {
    await chrome.alarms.clear(ALARM);
    await chrome.alarms.create(ALARM, { delayInMinutes: minutes, periodInMinutes: minutes });
  }
}

async function setBadge(text: string, color: string, title: string) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
  await chrome.action.setTitle({ title });
}

export async function show(notices: Notice[], links: Record<string, string>): Promise<number> {
  const iconUrl = chrome.runtime.getURL('icons/icon-128.png');
  let shown = 0;
  for (const n of notices) {
    links[n.id] = n.link;
    // D-189: a new message stays on screen until you click or close it (Windows would otherwise tuck it
    // into the notification centre after a few seconds), with a Reply button.
    const sticky = n.sticky ? { requireInteraction: true, priority: 2, buttons: [{ title: 'Reply' }] } : { priority: 1 };
    const options: chrome.notifications.NotificationOptions<true> = n.items?.length
      ? { type: 'list', iconUrl, title: n.title, message: n.message, items: n.items, ...sticky }
      : { type: 'basic', iconUrl, title: n.title, message: n.message, ...sticky };
    try {
      await chrome.notifications.create(n.id, options);
      shown += 1;
    } catch {
      // The browser refused (for example notifications blocked); the diagnostics line says so.
    }
  }
  return shown;
}

async function renewIfDue(summary: Summary) {
  if (!summary.device?.renew_due) return;
  try {
    const answer = await call<{ renewed: boolean; token?: string }>('/ext/renew', { method: 'POST' });
    if (answer.renewed && answer.token) await saveState({ token: answer.token });
  } catch {
    // Try again on the next poll; the old token keeps working until it expires.
  }
}

export async function poll(): Promise<void> {
  const state = await getState();
  const checked = new Date().toISOString();
  if (!state.token) {
    await saveState({ lastCheck: checked, lastResult: 'Not connected' });
    await setBadge(state.lastError ? '!' : '', BRAND.danger, 'TalentPath: open to connect this browser');
    await chrome.alarms.clear(ALARM); // signed out: stop polling
    await updateMenu([]);
    return;
  }
  let summary: Summary;
  try {
    summary = await call<Summary>('/ext/summary');
  } catch {
    const after = await getState();
    if (!after.token) {
      await setBadge('!', BRAND.danger, 'TalentPath: this browser was disconnected. Open to pair again.');
      await chrome.alarms.clear(ALARM);
      await updateMenu([]);
      return;
    }
    // Offline or the server is waking up: try again in 5 minutes.
    await saveState({ failures: state.failures + 1, lastCheck: checked, lastResult: 'Could not reach TalentPath; trying again in 5 minutes' });
    await schedule(nextInterval(false, state.failures + 1));
    return;
  }
  const prefs = summary.preferences ?? state.prefs;
  const since = state.since ?? baseline(summary.notifications, new Date());
  const fresh = state.since ? newItems(summary.notifications, state.seen, since) : [];
  const decided = plan(fresh, new Date(), prefs, state);
  const links = { ...state.links };
  const shown = await show(decided.show, links);
  const held = fresh.length - decided.show.length;
  await saveState({
    since,
    lastCheck: checked,
    lastResult: `OK: ${fresh.length} new, ${shown} shown${held > 0 ? `, ${held} held or grouped` : ''}`,
    user: summary.user,
    scopes: summary.scopes,
    prefs,
    seen: remember(state.seen, summary.notifications),
    pending: decided.pending,
    digestDay: decided.digestDay,
    links: Object.fromEntries(Object.entries(links).slice(-50)),
    failures: 0,
    lastError: '',
  });
  const count = badgeCount(summary.counts);
  await setBadge(badgeText(count), BRAND.primary, badgeLabel(summary.counts));
  await renewIfDue(summary);
  await schedule(nextInterval(await browserActive()));
  await updateMenu(summary.scopes);
}

/** The context menu exists only while a recruiter or HR is connected (their token has "leads"). */
export async function updateMenu(scopes: string[]): Promise<void> {
  await chrome.contextMenus.removeAll();
  if (scopes.includes('leads')) {
    chrome.contextMenus.create({
      id: MENU,
      title: 'Save page to TalentPath as a sourcing lead',
      contexts: ['page', 'link'],
    });
  }
}

/** D-186: open (or bring forward) the TalentPath window at a conversation or list. */
export async function openConversation(target: OpenTarget): Promise<void> {
  const state = await getState();
  const id = await openWindow(target, state.convWindow);
  if (id !== state.convWindow) await saveState({ convWindow: id });
}

chrome.runtime.onInstalled.addListener(() => {
  void getState().then((s) => updateMenu(s.scopes));
  void poll();
});

chrome.runtime.onStartup.addListener(() => void poll());

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM) void poll();
});

// Back to every minute as soon as the browser is used again.
chrome.windows.onFocusChanged.addListener((windowId) => {
  if (windowId === chrome.windows.WINDOW_ID_NONE) return;
  void getState().then(async (s) => {
    if (!s.token) return;
    const current = await chrome.alarms.get(ALARM);
    if (current && current.periodInMinutes !== ACTIVE_MINUTES) await poll();
  });
});

// D-186: a click on a pop-up opens the extension itself (its own window, so it stays open on any website)
// at that conversation, where you can read and reply; the site link stays one click away inside it.
function openFromNotice(id: string) {
  void getState().then(async (s) => {
    await chrome.notifications.clear(id);
    await openConversation(targetFor(s.links[id]));
  });
}

chrome.notifications.onClicked.addListener(openFromNotice);
// D-189: "Reply" on a message pop-up opens the same conversation, ready to type.
chrome.notifications.onButtonClicked.addListener((id) => openFromNotice(id));

chrome.windows.onRemoved.addListener((windowId) => {
  void getState().then((s) => (s.convWindow === windowId ? saveState({ convWindow: null }) : undefined));
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU) return;
  // Only the address (and the title when the browser gives it) is kept; the page is never read.
  const url = info.linkUrl || info.pageUrl || '';
  void saveState({ pendingLead: { url, title: info.linkUrl ? '' : (tab?.title ?? '') } }).then(() =>
    chrome.windows.create({ url: chrome.runtime.getURL('lead.html'), type: 'popup', width: 420, height: 620 }),
  );
});

chrome.runtime.onMessage.addListener((message: { type?: string; target?: OpenTarget }, _sender, reply) => {
  if (message?.type === 'open-window') {
    // Only the shape is taken from the message; readTarget checks the values.
    const target = readTarget(new URLSearchParams({ thread: message.target?.thread ?? '', tab: message.target?.tab ?? '' }).toString());
    void openConversation(target).then(() => reply({ ok: true }));
    return true;
  }
  if (message?.type === 'refresh' || message?.type === 'paired' || message?.type === 'signed-out') {
    void poll().then(() => reply({ ok: true }));
    return true;
  }
  return false;
});
