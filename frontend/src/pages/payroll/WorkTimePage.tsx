import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { EmptyState, ErrorNote, PageHeader, PageLoader, SelectField, StatTile, StatusBadge, TextField } from '@/components/ui';
import { api, qs } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { WorkTime } from '@/lib/payroll';

const STATUS_STYLE: Record<string, string> = {
  present: 'offer',
  absent: 'rejected',
  leave: 'technical',
  holiday: 'shortlisted',
  weekly_off: 'withdrawn',
  today: 'applied',
  upcoming: 'applied',
};

function isoDaysAgo(days: number): string {
  const d = new Date(Date.now() + 330 * 60_000 - days * 86_400_000);
  return d.toISOString().slice(0, 10);
}

/** Login and work time (Prompt 3): sign-in, sign-out, check-in, check-out and hours per day. */
export function WorkTimePage() {
  useDocumentTitle('Work time');
  const [from, setFrom] = useState(isoDaysAgo(6));
  const [to, setTo] = useState(isoDaysAgo(0));
  const [employee, setEmployee] = useState('');
  const [department, setDepartment] = useState('');
  const [status, setStatus] = useState('');
  const filters = { from, to, employee, department, status };
  const data = useQuery({ queryKey: ['worktime', filters], queryFn: () => api<WorkTime>(`/worktime${qs(filters)}`) });
  const d = data.data;
  const intro =
    d?.scope === 'all'
      ? 'Everyone in the organisation. No location is ever recorded.'
      : d?.scope === 'team'
        ? 'You and the people who report to you. No location is ever recorded.'
        : 'Your own days. No location is ever recorded.';
  return (
    <>
      <PageHeader
        title="Work time"
        intro={`${intro} First login and last logout come from signing in and out of TalentPath; hours come from check-in and check-out (or the sign-in times when there was no check-in).`}
      />
      <form className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5" onSubmit={(e) => e.preventDefault()} aria-label="Filters">
        <TextField label="From" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
        <TextField label="To" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
        {d && d.people.length > 1 && (
          <SelectField label="Employee" value={employee} onChange={(e) => setEmployee(e.target.value)}>
            <option value="">Everyone</option>
            {d.people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.code})
              </option>
            ))}
          </SelectField>
        )}
        {d && d.departments.length > 1 && (
          <SelectField label="Department" value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>
            {d.departments.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </SelectField>
        )}
        <SelectField label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option>
          {(d?.statuses ?? []).map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </SelectField>
      </form>
      {data.isPending && <PageLoader />}
      {data.isError && (
        <ErrorNote onRetry={() => void data.refetch()}>
          {data.error instanceof Error ? data.error.message : 'We could not load work time.'}
        </ErrorNote>
      )}
      {d && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <StatTile label="Present" value={d.totals.present} />
            <StatTile label="Absent" value={d.totals.absent} />
            <StatTile label="On leave" value={d.totals.on_leave} />
            <StatTile label="Late" value={d.totals.late} />
            <StatTile label="Left early" value={d.totals.early} />
            <StatTile label="Hours" value={d.totals.hours} />
          </div>
          <div className="mb-3 flex justify-end">
            <a href={`/api/worktime.csv${qs(filters)}`} className="text-sm font-semibold text-primary-strong underline" download>
              Download CSV
            </a>
          </div>
          {d.rows.length === 0 ? (
            <EmptyState title="No days match these filters" />
          ) : (
            <div className="glass max-h-[70vh] overflow-auto rounded-xl2" role="region" aria-label="Work time by day" tabIndex={0}>
              <table className="w-full min-w-[56rem] text-left text-sm">
                <caption className="sr-only">Work time by day and person, times in IST</caption>
                <thead className="sticky top-0 z-10 bg-white">
                  <tr className="border-b border-ink/10 text-muted">
                    {['Date', 'Employee', 'Status', 'First login', 'Last logout', 'Check-in', 'Check-out', 'Hours', 'Flags'].map((h) => (
                      <th key={h} scope="col" className="px-3 py-2 font-semibold">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {d.rows.map((r) => (
                    <tr key={`${r.employee}-${r.date}`} className="border-b border-ink/5">
                      <td className="whitespace-nowrap px-3 py-2">{formatDate(r.date)}</td>
                      <th scope="row" className="px-3 py-2 font-medium text-ink">
                        {r.name} <span className="font-normal text-muted">{r.code}</span>
                      </th>
                      <td className="px-3 py-2">
                        <StatusBadge
                          status={STATUS_STYLE[r.status] ?? 'applied'}
                          label={r.holiday ? `Holiday: ${r.holiday}` : r.status_label}
                        />
                      </td>
                      <td className="px-3 py-2 tabular-nums">{r.first_login ?? '–'}</td>
                      <td className="px-3 py-2 tabular-nums">{r.last_logout ?? '–'}</td>
                      <td className="px-3 py-2 tabular-nums">{r.check_in ?? '–'}</td>
                      <td className="px-3 py-2 tabular-nums">{r.check_out ?? (r.missing_checkout ? 'Missing' : '–')}</td>
                      <td className="px-3 py-2 tabular-nums">
                        {r.minutes ? r.hours : '–'}
                        {r.hours_from === 'logins' && <span className="block text-xs text-muted">from sign-in</span>}
                      </td>
                      <td className="px-3 py-2 text-xs">
                        {[r.late && 'Late', r.early && 'Left early', r.half_day_leave && 'Half-day leave'].filter(Boolean).join(', ') ||
                          '–'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {d.truncated && <p className="mt-2 text-sm text-muted">Showing the first 1,000 rows; the CSV has them all.</p>}
        </>
      )}
    </>
  );
}
