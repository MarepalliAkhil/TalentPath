/**
 * D-175, D-178: what new items become on the desktop.
 *
 * - Grouped by type: one item is its own notice; several of a type become one ("3 new applications").
 * - Types switched off in Settings never pop up (the badge still counts them).
 * - In quiet hours nothing pops up except essential items (an interview within 24 hours, an offer
 *   deadline); the rest are counted for the Morning summary.
 * - At the digest time one "Morning summary" lists the counts per type. When the server has already
 *   sent its Morning summary (it holds the same items), that one is shown instead, never both.
 */
import { countLabel, GROUP_WORDS, type Prefs } from './prefs';
import { isQuiet, localDay, reached } from './quiet';

export interface Item {
  id: string;
  kind?: string;
  title: string;
  body: string;
  link: string;
  read: boolean;
  created_at: string;
  /** Desktop notification type (applications, interviews, messages, ...). */
  group?: string;
  /** Never held back by quiet hours. */
  essential?: boolean;
  /** Arrived during the person's quiet hours (the server held it). */
  held?: boolean;
}

export interface Pending {
  counts: Record<string, number>;
}

export interface Plan {
  show: Notice[];
  pending: Pending;
  /** Day of the last Morning summary (so it shows once a day). */
  digestDay: string | null;
}

export interface Notice {
  id: string;
  title: string;
  message: string;
  items?: { title: string; message: string }[];
  link: string;
  /** D-189: stays on screen until clicked or closed (new messages), with a Reply button. */
  sticky?: boolean;
}

export const MAX_SEEN = 200;
/** D-189: at most this many conversations get their own message pop-up in one check. */
export const MAX_MESSAGE_POPUPS = 4;
const SUMMARY_KIND = 'morning_summary';

/**
 * Unread items not shown before. `since` (D-182) is the newest item's time when this browser was
 * paired: older items are history, not news, so the first check does not flood the screen.
 */
export function newItems(items: Item[], seen: string[], since: string | null = null): Item[] {
  const known = new Set(seen);
  const after = since ? Date.parse(since) : Number.NEGATIVE_INFINITY;
  return items.filter((n) => !n.read && !known.has(n.id) && Date.parse(n.created_at) > after);
}

/** The time to start from on the first check after pairing (the newest item, or now). */
export function baseline(items: Item[], now: Date): string {
  const newest = items.reduce((max, n) => Math.max(max, Date.parse(n.created_at) || 0), 0);
  return new Date(Math.max(newest, 0) || now.getTime()).toISOString();
}

export function remember(seen: string[], items: Item[]): string[] {
  const merged = [...items.map((n) => n.id), ...seen.filter((id) => !items.some((n) => n.id === id))];
  return merged.slice(0, MAX_SEEN);
}

export function emptyPending(): Pending {
  return { counts: {} };
}

/** Older builds kept {count, titles}; anything unreadable starts again from zero. */
export function normalisePending(value: unknown): Pending {
  const counts = (value as Pending | null)?.counts;
  return counts && typeof counts === 'object' ? { counts: { ...counts } } : emptyPending();
}

export function pendingTotal(pending: Pending): number {
  return Object.values(pending.counts).reduce((a, b) => a + b, 0);
}

function groupOf(n: Item): string {
  return n.group && GROUP_WORDS[n.group] ? n.group : 'system';
}

/**
 * D-189: messages are never lumped together: each conversation gets its own pop-up (the newest message,
 * with "+N more" when the same person wrote several), so a click opens the conversation with the person who
 * wrote. Past MAX_MESSAGE_POPUPS conversations, the rest become one "N more messages" pop-up.
 */
function messageNotices(list: Item[]): Notice[] {
  const byThread = new Map<string, Item[]>();
  for (const n of list) {
    const key = n.link || n.id;
    byThread.set(key, [...(byThread.get(key) ?? []), n]);
  }
  const newest = (a: Item, b: Item) => Date.parse(b.created_at) - Date.parse(a.created_at);
  const threads = [...byThread.values()].map((items) => [...items].sort(newest));
  threads.sort((a, b) => newest(a[0], b[0]));
  const notices: Notice[] = threads.slice(0, MAX_MESSAGE_POPUPS).map((items) => {
    const [latest] = items;
    return {
      id: `n:${latest.id}`,
      title: items.length > 1 ? `${latest.title} (+${items.length - 1} more)` : latest.title,
      message: latest.body || 'Open TalentPath to read it.',
      link: latest.link || '/messages',
      sticky: true,
    };
  });
  const rest = threads.slice(MAX_MESSAGE_POPUPS).flat();
  if (rest.length) {
    notices.push({
      id: `g:messages:${rest[0].id}`,
      title: countLabel('messages', rest.length),
      message: rest.slice(0, 3).map((n) => n.title).join(' · '),
      items: rest.slice(0, 5).map((n) => ({ title: n.title, message: n.body.slice(0, 80) })),
      link: '/messages',
    });
  }
  return notices;
}

/** One notice per item when a type has one new item; one grouped notice per type otherwise (messages: per conversation). */
export function group(items: Item[]): Notice[] {
  const byGroup = new Map<string, Item[]>();
  for (const n of items) byGroup.set(groupOf(n), [...(byGroup.get(groupOf(n)) ?? []), n]);
  const notices: Notice[] = [];
  for (const [key, list] of byGroup) {
    if (key === 'messages') {
      notices.push(...messageNotices(list));
      continue;
    }
    if (list.length === 1) {
      const [n] = list;
      notices.push({ id: `n:${n.id}`, title: n.title, message: n.body || 'Open TalentPath to see it.', link: n.link || '/notifications' });
    } else {
      notices.push({
        id: `g:${key}:${list[0].id}`,
        title: countLabel(key, list.length),
        message: list
          .slice(0, 3)
          .map((n) => n.title)
          .join(' · '),
        items: list.slice(0, 5).map((n) => ({ title: n.title, message: n.body.slice(0, 80) })),
        link: key === 'messages' ? '/messages' : '/notifications',
      });
    }
  }
  return notices;
}

export function summaryNotice(pending: Pending): Notice {
  const parts = Object.keys(GROUP_WORDS)
    .filter((key) => (pending.counts[key] ?? 0) > 0)
    .map((key) => countLabel(key, pending.counts[key]));
  return {
    id: 'digest',
    title: 'Morning summary',
    message: `While you were away: ${parts.join(', ')}.`,
    link: '/notifications',
  };
}

/** Decide what to show for the new items of one poll. */
export function plan(fresh: Item[], now: Date, prefs: Prefs, state: { pending: Pending; digestDay: string | null }): Plan {
  const pending = normalisePending(state.pending);
  const wanted = fresh.filter((n) => n.essential || n.kind === SUMMARY_KIND || prefs.desktop_types[groupOf(n)] !== false);
  const quiet = prefs.quiet_enabled && isQuiet(now, prefs.quiet_start, prefs.quiet_end, prefs.time_zone);
  const add = (n: Item) => {
    pending.counts[groupOf(n)] = (pending.counts[groupOf(n)] ?? 0) + 1;
  };
  if (quiet) {
    const urgent = wanted.filter((n) => n.essential && n.kind !== SUMMARY_KIND);
    wanted.filter((n) => !n.essential && n.kind !== SUMMARY_KIND).forEach(add);
    return { show: group(urgent), pending, digestDay: state.digestDay };
  }
  const show: Notice[] = [];
  const today = localDay(now, prefs.time_zone);
  let digestDay = state.digestDay;
  const server = wanted.find((n) => n.kind === SUMMARY_KIND);
  // Items the server held overnight are covered by the summary, not shown one by one.
  const rest = wanted.filter((n) => n.kind !== SUMMARY_KIND);
  rest.filter((n) => n.held && !n.essential).forEach(add);
  if (server) {
    if (digestDay !== today) show.push({ id: `n:${server.id}`, title: 'Morning summary', message: server.body, link: server.link || '/notifications' });
    digestDay = today;
    pending.counts = {};
  } else if (pendingTotal(pending) > 0 && reached(now, prefs.digest_time, prefs.time_zone)) {
    if (digestDay !== today) show.push(summaryNotice(pending));
    digestDay = today;
    pending.counts = {};
  }
  show.push(...group(rest.filter((n) => !n.held || n.essential)));
  return { show, pending, digestDay };
}

/**
 * D-189: how often to check. Every 30 seconds while a browser window is in use, every minute while you are
 * in another app (YouTube, a game, Word: Chrome still runs in the background, and that is when a pop-up
 * matters most), every 5 minutes only when the server cannot be reached. Chrome 120+ allows 30 seconds;
 * older versions round it up to a minute.
 */
export const ACTIVE_MINUTES = 0.5;
export const BACKGROUND_MINUTES = 1;
export const IDLE_MINUTES = 5;

export function nextInterval(active: boolean, failures = 0): number {
  if (failures > 0) return IDLE_MINUTES;
  return active ? ACTIVE_MINUTES : BACKGROUND_MINUTES;
}
