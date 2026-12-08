import { useCallback, useEffect, useState } from 'react';
import type { PublicJob } from './types';

/**
 * "Your shortlist" (UI Part 2, D-157): jobs a person marks with + on a job card, to compare later.
 *
 * Saved in this browser only: `tp-shortlist` for visitors and `tp-shortlist:<user id>` once signed in, so
 * two people on one computer keep separate lists. Nothing is sent to the server (there is no shortlist
 * API, and this redesign adds no write endpoints). Storage can be blocked or full: every read and write
 * is wrapped in try/catch, and the list then lives for this page view only.
 */
export interface ShortlistItem {
  slug: string;
  title: string;
  company: string;
  department: string;
  location: string;
  work_mode_label: string;
  ctc: string | null;
  skills: string[];
}

export const SHORTLIST_LIMIT = 12;
export const COMPARE_LIMIT = 3;
const KEY = 'tp-shortlist';
const EVENT = 'tp-shortlist';
const keyFor = (userId?: string | null) => (userId ? `${KEY}:${userId}` : KEY);

let memory: Record<string, ShortlistItem[]> = {};

function store(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readShortlist(userId?: string | null): ShortlistItem[] {
  const key = keyFor(userId);
  try {
    const raw = store()?.getItem(key);
    if (raw) {
      const parsed = JSON.parse(raw) as unknown;
      if (Array.isArray(parsed))
        return parsed.filter((i): i is ShortlistItem => Boolean(i && typeof i.slug === 'string')).slice(0, SHORTLIST_LIMIT);
    }
  } catch {
    // unreadable: fall back to this page view's copy
  }
  return memory[key] ?? [];
}

function writeShortlist(userId: string | null | undefined, items: ShortlistItem[]) {
  const key = keyFor(userId);
  memory = { ...memory, [key]: items };
  try {
    store()?.setItem(key, JSON.stringify(items));
  } catch {
    // storage blocked or full: kept in memory until the page is reloaded
  }
  window.dispatchEvent(new CustomEvent(EVENT));
}

export function itemFrom(job: PublicJob): ShortlistItem {
  return {
    slug: job.slug,
    title: job.title,
    company: job.company?.name ?? '',
    department: job.department.name,
    location: job.location.name,
    work_mode_label: job.work_mode_label,
    ctc: job.ctc?.label ?? null,
    skills: job.required_skills.map((s) => s.name),
  };
}

/** The shortlist for this person, kept in step across every component on the page. */
export function useShortlist(userId?: string | null) {
  const [items, setItems] = useState(() => readShortlist(userId));
  useEffect(() => {
    const sync = () => setItems(readShortlist(userId));
    sync();
    window.addEventListener(EVENT, sync);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener(EVENT, sync);
      window.removeEventListener('storage', sync);
    };
  }, [userId]);

  const has = useCallback((slug: string) => items.some((i) => i.slug === slug), [items]);
  const add = useCallback(
    (item: ShortlistItem) => {
      const current = readShortlist(userId);
      if (current.some((i) => i.slug === item.slug)) return true;
      if (current.length >= SHORTLIST_LIMIT) return false;
      writeShortlist(userId, [...current, item]);
      return true;
    },
    [userId],
  );
  const remove = useCallback(
    (slug: string) =>
      writeShortlist(
        userId,
        readShortlist(userId).filter((i) => i.slug !== slug),
      ),
    [userId],
  );
  const clear = useCallback(() => writeShortlist(userId, []), [userId]);
  return { items, has, add, remove, clear };
}
