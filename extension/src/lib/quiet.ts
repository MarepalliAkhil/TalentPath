/**
 * D-175, D-178: quiet hours (default 21:00 to 08:00 in the person's time zone, editable on the profile
 * or in the extension's Settings). In quiet hours no desktop notification pops up except essential
 * ones (an interview within 24 hours, an offer deadline); the badge still updates.
 */

export function minutesOf(hhmm: string): number | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  if (!match) return null;
  const h = Number(match[1]);
  const m = Number(match[2]);
  if (h > 23 || m > 59) return null;
  return h * 60 + m;
}

/** The wall-clock parts of `now` in a time zone (the browser's own when none is given). */
export function localParts(now: Date, timeZone?: string): { year: number; month: number; day: number; minutes: number } {
  if (!timeZone) {
    return { year: now.getFullYear(), month: now.getMonth() + 1, day: now.getDate(), minutes: now.getHours() * 60 + now.getMinutes() };
  }
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat('en-GB', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(now);
  } catch {
    return localParts(now); // an unknown zone: the browser's own clock
  }
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0);
  return { year: get('year'), month: get('month'), day: get('day'), minutes: (get('hour') % 24) * 60 + get('minute') };
}

/** True when `now` is inside [start, end) in that time zone; a window may run over midnight. */
export function isQuiet(now: Date, start: string, end: string, timeZone?: string): boolean {
  const s = minutesOf(start);
  const e = minutesOf(end);
  if (s === null || e === null || s === e) return false;
  const t = localParts(now, timeZone).minutes;
  return s < e ? t >= s && t < e : t >= s || t < e;
}

/** True once the local time has reached HH:MM today. */
export function reached(now: Date, hhmm: string, timeZone?: string): boolean {
  const target = minutesOf(hhmm);
  return target !== null && localParts(now, timeZone).minutes >= target;
}

export function localDay(now: Date, timeZone?: string): string {
  const p = localParts(now, timeZone);
  return `${p.year}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`;
}
