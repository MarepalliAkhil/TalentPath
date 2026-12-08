import { useId, useMemo, useState } from 'react';
import { errorText } from '@/lib/pipeline';
import { ist, istRange } from '@/lib/interviews';
import type { Slot } from '@/lib/types';
import { Icon } from './Icon';
import { Button, ErrorNote } from './ui';

const dayFmt = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });
const timeFmt = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: 'Asia/Kolkata' });

/**
 * UI Part 2: a booking card. Date pills narrow the times (all days by default); each time is a chip
 * (a radio button underneath, so the keyboard and screen readers work as before).
 *
 * Pick one of HIRA's slots. Choosing a slot holds it for a short while (so no one
 * else can take it); "Confirm" books it. Shared by the dashboard and the email link page.
 */
export function SlotPicker({
  slots,
  holdMinutes = 30,
  onHold,
  onConfirm,
  legend,
}: {
  slots: Slot[];
  holdMinutes?: number;
  onHold: (slotId: string) => Promise<{ slot: Slot }>;
  onConfirm: (slotId: string) => Promise<unknown>;
  legend: string;
}) {
  const name = useId();
  const [chosen, setChosen] = useState<string>(() => slots.find((s) => s.status === 'held')?.id ?? '');
  const [heldUntil, setHeldUntil] = useState<string | null>(() => slots.find((s) => s.status === 'held')?.held_until ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [day, setDay] = useState('all');
  const days = useMemo(() => {
    const out = new Map<string, Slot[]>();
    for (const slot of slots) {
      const key = dayFmt.format(new Date(slot.starts_at));
      out.set(key, [...(out.get(key) ?? []), slot]);
    }
    return [...out.entries()];
  }, [slots]);

  const pick = async (slotId: string) => {
    setChosen(slotId);
    setError('');
    setBusy(true);
    try {
      const result = await onHold(slotId);
      setHeldUntil(result.slot.held_until);
    } catch (e) {
      setHeldUntil(null);
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await onConfirm(chosen);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (slots.length === 0) {
    return <p className="text-sm text-muted">HIRA is looking for new times. You will get an email as soon as there are slots to pick.</p>;
  }
  const shown = day === 'all' ? days : days.filter(([d]) => d === day);
  return (
    <div className="glass-subtle flex flex-col gap-3 rounded-xl2 p-4">
      {days.length > 1 && (
        <div role="group" aria-label="Show times for" className="flex flex-wrap gap-2">
          {[['all', 'All days'] as const, ...days.map(([d]) => [d, d] as const)].map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={day === key}
              onClick={() => setDay(key)}
              className={`press inline-flex min-h-10 items-center gap-1.5 rounded-full px-4 text-sm font-semibold ${
                day === key ? 'bg-midnight text-[#F2F0E9]' : 'glass-pill text-ink-soft hover:text-ink'
              }`}
            >
              {key !== 'all' && <Icon name="calendar" className="h-4 w-4" />}
              {label}
            </button>
          ))}
        </div>
      )}
      <fieldset>
        <legend className="mb-2 text-sm font-semibold text-ink">{legend}</legend>
        <div className="flex flex-col gap-3">
          {shown.map(([d, list]) => (
            <div key={d}>
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted" aria-hidden="true">
                {d}
              </p>
              <div className="flex flex-wrap gap-2">
                {list.map((slot) => (
                  <label
                    key={slot.id}
                    className={`inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border px-4 text-sm font-semibold transition-[transform,background-color] duration-150 focus-within:ring-2 focus-within:ring-primary focus-within:ring-offset-2 ${
                      chosen === slot.id
                        ? 'border-midnight/50 bg-lime text-midnight shadow-glow-lime'
                        : 'border-ink/15 bg-white text-ink hover:-translate-y-0.5 hover:border-primary'
                    }`}
                  >
                    <input
                      type="radio"
                      name={name}
                      value={slot.id}
                      checked={chosen === slot.id}
                      onChange={() => void pick(slot.id)}
                      disabled={busy}
                      className="h-4 w-4 accent-[#0B3048]"
                    />
                    <span aria-hidden="true">
                      {timeFmt.format(new Date(slot.starts_at))} to {timeFmt.format(new Date(slot.ends_at))}
                    </span>
                    <span className="sr-only">{istRange(slot.starts_at, slot.ends_at)}</span>
                  </label>
                ))}
              </div>
            </div>
          ))}
        </div>
      </fieldset>
      <p role="status" aria-live="polite" className="min-h-5 text-sm text-ink-soft">
        {chosen && heldUntil ? `Held for you until ${ist(heldUntil)}. Confirm within ${holdMinutes} minutes.` : ''}
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Button className="self-start" onClick={() => void confirm()} disabled={!chosen || !heldUntil || busy}>
        Confirm this time
      </Button>
    </div>
  );
}
