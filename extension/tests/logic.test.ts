import { describe, expect, it } from 'vitest';
import { badgeCount, badgeLabel, badgeText } from '../src/lib/badge';
import { emptyPending, group, newItems, nextInterval, normalisePending, plan, remember, type Item } from '../src/lib/digest';
import { DEFAULT_PREFS, type Prefs } from '../src/lib/prefs';
import { isQuiet, localDay, minutesOf, reached } from '../src/lib/quiet';

/** A moment given as India time (UTC+5:30), whatever time zone the test machine uses. */
const ist = (hh: number, mm = 0, day = 16) => new Date(Date.UTC(2026, 11, day, hh, mm) - 330 * 60_000);
const item = (id: string, extra: Partial<Item> = {}): Item => ({
  id,
  title: `Title ${id}`,
  body: `Body ${id}`,
  link: `/x/${id}`,
  read: false,
  created_at: '2026-12-16T09:00:00Z',
  group: 'applications',
  ...extra,
});
// D-182: quiet hours are off by default; these tests are for a person who switched them on
// (21:00 to 08:00 India time, summary at 08:30).
const prefs: Prefs = { ...DEFAULT_PREFS, quiet_enabled: true };
const empty = { pending: emptyPending(), digestDay: null };

describe('badge', () => {
  it('counts unread notifications and conversations, not actions', () => {
    expect(badgeCount({ unread: 3, messages: 2, actions: 9 })).toBe(5);
    expect(badgeCount({})).toBe(0);
  });
  it('shows nothing at zero and caps at 99+', () => {
    expect(badgeText(0)).toBe('');
    expect(badgeText(-1)).toBe('');
    expect(badgeText(7)).toBe('7');
    expect(badgeText(99)).toBe('99');
    expect(badgeText(100)).toBe('99+');
  });
  it('describes the counts for screen readers', () => {
    expect(badgeLabel({ unread: 1, messages: 0, actions: 2 })).toBe(
      'TalentPath: 1 unread notifications, 0 unread conversations, 2 quick actions waiting',
    );
  });
});

describe('quiet hours in the person’s time zone', () => {
  it('reads HH:MM and refuses nonsense', () => {
    expect(minutesOf('08:30')).toBe(510);
    expect(minutesOf('24:00')).toBeNull();
    expect(minutesOf('8')).toBeNull();
  });
  it('covers an overnight window, start included and end excluded', () => {
    const tz = 'Asia/Kolkata';
    expect(isQuiet(ist(21, 0), '21:00', '08:00', tz)).toBe(true);
    expect(isQuiet(ist(23, 59), '21:00', '08:00', tz)).toBe(true);
    expect(isQuiet(ist(3), '21:00', '08:00', tz)).toBe(true);
    expect(isQuiet(ist(7, 59), '21:00', '08:00', tz)).toBe(true);
    expect(isQuiet(ist(8, 0), '21:00', '08:00', tz)).toBe(false);
    expect(isQuiet(ist(20, 59), '21:00', '08:00', tz)).toBe(false);
  });
  it('uses the chosen time zone, not the computer’s', () => {
    // 22:00 in India is 16:30 in London: quiet in India, not in London.
    expect(isQuiet(ist(22), '21:00', '08:00', 'Asia/Kolkata')).toBe(true);
    expect(isQuiet(ist(22), '21:00', '08:00', 'Europe/London')).toBe(false);
    expect(localDay(ist(2, 0, 17), 'Asia/Kolkata')).toBe('2026-12-17');
    expect(localDay(ist(2, 0, 17), 'America/New_York')).toBe('2026-12-16');
    expect(reached(ist(8, 30), '08:30', 'Asia/Kolkata')).toBe(true);
    expect(reached(ist(8, 29), '08:30', 'Asia/Kolkata')).toBe(false);
  });
  it('covers a same-day window and is off when start equals end', () => {
    expect(isQuiet(ist(13), '12:00', '14:00', 'Asia/Kolkata')).toBe(true);
    expect(isQuiet(ist(14), '12:00', '14:00', 'Asia/Kolkata')).toBe(false);
    expect(isQuiet(ist(13), '09:00', '09:00', 'Asia/Kolkata')).toBe(false);
  });
});

describe('new items, grouping and the Morning summary', () => {
  it('finds unread items not seen before and remembers them', () => {
    const fresh = newItems([item('a'), item('b', { read: true }), item('c')], ['c']);
    expect(fresh.map((n) => n.id)).toEqual(['a']);
    expect(remember(['c', 'old'], [item('a'), item('c')])).toEqual(['a', 'c', 'old']);
    expect(remember([], Array.from({ length: 300 }, (_, i) => item(String(i))))).toHaveLength(200);
  });
  it('groups by type: one notice for a single item, "3 new applications" for several', () => {
    expect(group([item('a')])).toEqual([{ id: 'n:a', title: 'Title a', message: 'Body a', link: '/x/a' }]);
    const notices = group([item('a'), item('b'), item('c'), item('m', { group: 'messages', link: '/messages/t1' })]);
    expect(notices.map((n) => n.title)).toEqual(['3 new applications', 'Title m']);
    expect(notices[0].items).toHaveLength(3);
    expect(notices[1].link).toBe('/messages/t1');
  });
  it('gives each conversation its own pop-up that stays on screen, opening the person who wrote (D-189)', () => {
    const msg = (id: string, thread: string, minute: number, who: string) =>
      item(id, { group: 'messages', link: `/messages/${thread}`, title: `New message from ${who}`, created_at: `2026-12-17T10:0${minute}:00Z` });
    const notices = group([msg('m1', 't1', 1, 'Asha'), msg('m2', 't2', 2, 'Ravi'), msg('m3', 't1', 3, 'Asha')]);
    expect(notices).toEqual([
      { id: 'n:m3', title: 'New message from Asha (+1 more)', message: 'Body m3', link: '/messages/t1', sticky: true },
      { id: 'n:m2', title: 'New message from Ravi', message: 'Body m2', link: '/messages/t2', sticky: true },
    ]);
    // Past four conversations the rest are one grouped pop-up that opens the Messages list.
    const many = group(Array.from({ length: 6 }, (_, i) => msg(`k${i}`, `t${i}`, i, `P${i}`)));
    expect(many.filter((n) => n.sticky).map((n) => n.link)).toEqual(['/messages/t5', '/messages/t4', '/messages/t3', '/messages/t2']);
    expect(many[4]).toMatchObject({ title: '2 messages', link: '/messages' });
    expect(many[4].sticky).toBeUndefined();
  });
  it('holds non-essential items in quiet hours but never an interview within 24 hours', () => {
    const night = plan([item('a'), item('b'), item('i', { group: 'interviews', essential: true, title: 'Interview in 1 hour' })], ist(23), prefs, empty);
    expect(night.show.map((n) => n.title)).toEqual(['Interview in 1 hour']);
    expect(night.pending.counts).toEqual({ applications: 2 });
  });
  it('sends one Morning summary at the digest time, then new items as usual', () => {
    const night = plan([item('a'), item('b'), item('m', { group: 'messages' })], ist(23), prefs, empty);
    const early = plan([], ist(8, 10, 17), prefs, { pending: night.pending, digestDay: null });
    expect(early.show).toEqual([]); // quiet hours ended at 08:00, the summary waits for 08:30
    const morning = plan([item('c')], ist(8, 31, 17), prefs, { pending: early.pending, digestDay: null });
    expect(morning.show.map((n) => n.title)).toEqual(['Morning summary', 'Title c']);
    expect(morning.show[0].message).toBe('While you were away: 2 new applications, 1 message.');
    expect(morning.pending.counts).toEqual({});
    expect(morning.digestDay).toBe('2026-12-17');
    const again = plan([], ist(9, 0, 17), prefs, { pending: { counts: { applications: 1 } }, digestDay: '2026-12-17' });
    expect(again.show).toEqual([]); // once a day
  });
  it('shows the server’s Morning summary instead of its own, never both', () => {
    const pending = { counts: { applications: 2 } };
    const server = item('s', { kind: 'morning_summary', group: 'system', essential: true, body: 'While you were away: 2 new applications.' });
    const shown = plan([server], ist(8, 30, 17), prefs, { pending, digestDay: null });
    expect(shown.show).toEqual([{ id: 'n:s', title: 'Morning summary', message: 'While you were away: 2 new applications.', link: '/x/s' }]);
    const late = plan([server], ist(8, 40, 17), prefs, { pending: emptyPending(), digestDay: '2026-12-17' });
    expect(late.show).toEqual([]);
  });
  it('skips notification types switched off, unless essential', () => {
    const off = { ...prefs, desktop_types: { ...prefs.desktop_types, applications: false } };
    const day = plan([item('a'), item('i', { group: 'interviews' })], ist(11), off, empty);
    expect(day.show.map((n) => n.title)).toEqual(['Title i']);
    const urgent = plan([item('o', { group: 'applications', essential: true })], ist(11), off, empty);
    expect(urgent.show).toHaveLength(1);
  });
  it('pops items up at night when the person switched quiet hours off', () => {
    const noQuiet = { ...prefs, quiet_enabled: false };
    expect(plan([item('a')], ist(23), noQuiet, empty).show).toHaveLength(1);
  });
  it('reads older saved state safely', () => {
    expect(normalisePending({ count: 3, titles: ['x'] })).toEqual({ counts: {} });
    expect(normalisePending({ counts: { messages: 2 } })).toEqual({ counts: { messages: 2 } });
  });
  it('polls every minute while the browser is in use and every 5 minutes when idle or failing', () => {
    // D-189: 30 seconds in the browser, every minute while you are in another app, 5 when unreachable.
    expect(nextInterval(true)).toBe(0.5);
    expect(nextInterval(false)).toBe(1);
    expect(nextInterval(true, 2)).toBe(5);
    expect(nextInterval(false, 1)).toBe(5);
  });
});

describe('D-182: the first check after pairing', () => {
  it('starts from the newest item, so older ones are not shown as new', async () => {
    const { baseline } = await import('../src/lib/digest');
    const items = [item('a', { created_at: '2026-12-16T09:00:00Z' }), item('b', { created_at: '2026-12-16T10:00:00Z' })];
    const since = baseline(items, new Date('2026-12-17T00:00:00Z'));
    expect(since).toBe('2026-12-16T10:00:00.000Z');
    expect(newItems(items, [], since)).toEqual([]);
    expect(newItems([...items, item('c', { created_at: '2026-12-16T10:05:00Z' })], [], since).map((n) => n.id)).toEqual(['c']);
    expect(baseline([], new Date('2026-12-17T00:00:00Z'))).toBe('2026-12-17T00:00:00.000Z');
  });
  it('has quiet hours off unless the person switches them on', () => {
    expect(DEFAULT_PREFS.quiet_enabled).toBe(false);
    expect(plan([item('a')], ist(23), DEFAULT_PREFS, empty).show).toHaveLength(1);
  });
});
