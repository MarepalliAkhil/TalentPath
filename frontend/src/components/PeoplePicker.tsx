import { useState } from 'react';
import { usePeople, type PeopleKind, type PickerPerson } from '@/lib/people';
import { SelectField, TextField } from './ui';

/**
 * The one people picker (D-165): users of one kind (recruiter, hr, manager, interviewer) with a search box.
 * Active people (invite accepted) can be chosen; invites not accepted yet are listed greyed out as
 * "Invite pending" and cannot be chosen; deactivated people never appear. Same department first.
 * The list refreshes on focus and every 30 seconds, so a colleague who just accepted their invite shows up
 * without reloading anything.
 */
function optionLabel(p: PickerPerson): string {
  const dept = p.department ? ` · ${p.department.name}` : '';
  return p.selectable ? `${p.name}${dept}` : `${p.name}${dept} (Invite pending)`;
}

export function PeoplePicker({
  label,
  kind,
  value,
  onChange,
  department,
  noneLabel,
  hint,
  error,
  current,
  excludeIds = [],
  required,
  disabled,
}: {
  label: string;
  kind: PeopleKind;
  value: string;
  onChange: (id: string) => void;
  department?: string;
  /** When given, an empty choice with this text is offered first. */
  noneLabel?: string;
  hint?: string;
  error?: string;
  /** The person chosen now, shown even when the search would hide them. */
  current?: { id: string; name: string } | null;
  excludeIds?: string[];
  required?: boolean;
  disabled?: boolean;
}) {
  const [q, setQ] = useState('');
  const people = usePeople(kind, department, q);
  const list = (people.data?.results ?? []).filter((p) => !excludeIds.includes(p.id));
  const showCurrent = current && value === current.id && !list.some((p) => p.id === current.id);
  const note = pendingNote(list);
  return (
    <div className="flex flex-col gap-2" data-picker={kind}>
      {!disabled && (
        <TextField
          label={`Search ${label.toLowerCase()}`}
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Type a name or email"
          autoComplete="off"
        />
      )}
      <SelectField
        label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        hint={people.isError ? 'Could not load the list. It retries on its own.' : [hint, note].filter(Boolean).join(' ') || undefined}
        error={error}
        required={required}
        disabled={disabled}
      >
        {noneLabel !== undefined ? <option value="">{noneLabel}</option> : <option value="">Choose…</option>}
        {showCurrent && <option value={current.id}>{current.name}</option>}
        {list.map((p) => (
          <option key={p.id} value={p.id} disabled={!p.selectable}>
            {optionLabel(p)}
          </option>
        ))}
        {people.isSuccess && list.length === 0 && (
          <option value="__none" disabled>
            {q ? 'Nobody matches that search' : 'Nobody to choose yet'}
          </option>
        )}
      </SelectField>
    </div>
  );
}

/** Several people at once (an interview panel): a search box and a checkbox list. */
export function PeopleMultiPicker({
  label,
  kind,
  values,
  onChange,
  department,
  hint,
  current = [],
}: {
  label: string;
  kind: PeopleKind;
  values: string[];
  onChange: (ids: string[]) => void;
  department?: string;
  hint?: string;
  current?: { id: string; name: string }[];
}) {
  const [q, setQ] = useState('');
  const people = usePeople(kind, department, q);
  const list = people.data?.results ?? [];
  const extra = current.filter((c) => values.includes(c.id) && !list.some((p) => p.id === c.id));
  const toggle = (id: string, on: boolean) => onChange(on ? [...values, id] : values.filter((v) => v !== id));
  const note = pendingNote(list);
  return (
    <fieldset className="rounded-xl border border-ink/10 p-3" data-picker={kind}>
      <legend className="px-1 text-sm font-semibold text-ink">{label}</legend>
      {(hint || note) && <p className="mb-2 text-xs text-muted">{[hint, note].filter(Boolean).join(' ')}</p>}
      <TextField label={`Search ${label.toLowerCase()}`} type="search" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul className="mt-2 max-h-56 overflow-y-auto">
        {extra.map((p) => (
          <li key={p.id}>
            <label className="flex min-h-10 items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4" checked onChange={(e) => toggle(p.id, e.target.checked)} />
              {p.name}
            </label>
          </li>
        ))}
        {list.map((p) => (
          <li key={p.id}>
            <label className={`flex min-h-10 items-center gap-2 text-sm ${p.selectable ? 'text-ink' : 'text-muted'}`}>
              <input
                type="checkbox"
                className="h-4 w-4"
                checked={values.includes(p.id)}
                disabled={!p.selectable}
                onChange={(e) => toggle(p.id, e.target.checked)}
              />
              {optionLabel(p)}
            </label>
          </li>
        ))}
        {people.isSuccess && list.length === 0 && extra.length === 0 && (
          <li className="py-2 text-sm text-muted">{q ? 'Nobody matches that search.' : 'Nobody to choose yet.'}</li>
        )}
      </ul>
      <p className="mt-1 text-xs text-muted" aria-live="polite">
        {values.length} chosen
      </p>
    </fieldset>
  );
}

/** Why someone is greyed out: invited, but no password set yet (the invite link expires; admins can resend it). */
function pendingNote(list: PickerPerson[]): string {
  const n = list.filter((p) => !p.selectable).length;
  if (n === 0) return '';
  return `${n} ${n === 1 ? 'person has' : 'people have'} not accepted their invite yet (greyed out): they can be chosen once they set a password.`;
}
