import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ResultTable } from '@/components/ResultTable';
import { Button, ErrorNote, PageHeader, PageLoader, SelectField, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import type { ReportInfo, ReportResult, Signal } from '@/lib/performance';
import { errorText } from '@/lib/pipeline';

interface Pending {
  leave: number;
  regularisations: number;
  payroll_to_submit: number;
  reviews_to_write: number;
  links: Record<string, string>;
}

const PENDING_LABELS: [keyof Omit<Pending, 'links'>, string][] = [
  ['leave', 'Leave requests'],
  ['regularisations', 'Attendance corrections'],
  ['payroll_to_submit', 'Payroll to submit to HR'],
  ['reviews_to_write', 'Reviews to write'],
];

function Reports() {
  const list = useQuery({ queryKey: ['insights', 'reports'], queryFn: () => api<{ results: ReportInfo[] }>('/insights/reports') });
  const [report, setReport] = useState('');
  const [params, setParams] = useState<Record<string, string>>({});
  const run = useMutation({
    mutationFn: () => api<ReportResult>('/insights/reports', { method: 'POST', body: { report, params } }),
  });
  if (list.isPending) return <PageLoader />;
  if (list.isError) return <ErrorNote onRetry={() => void list.refetch()}>We could not load the reports.</ErrorNote>;
  const chosen = list.data.results.find((r) => r.id === report);
  return (
    <section aria-labelledby="reports-heading" className="glass mb-6 rounded-xl2 p-5">
      <h2 id="reports-heading" className="mb-1 font-display text-xl font-semibold text-ink">
        Team reports
      </h2>
      <p className="mb-3 text-sm text-ink-soft">
        A fixed list of approved reports over your direct reports only. HIRA answers questions with the same reports.
      </p>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          run.mutate();
        }}
      >
        <SelectField label="Report" value={report} onChange={(e) => (setReport(e.target.value), setParams({}))}>
          <option value="">Choose a report</option>
          {list.data.results.map((r) => (
            <option key={r.id} value={r.id}>
              {r.title}
            </option>
          ))}
        </SelectField>
        {chosen?.params.map((p) => (
          <TextField
            key={p.name}
            label={p.label}
            type={p.kind === 'month' ? 'month' : 'number'}
            value={params[p.name] ?? ''}
            onChange={(e) => setParams({ ...params, [p.name]: e.target.value })}
          />
        ))}
        <Button type="submit" disabled={!report || run.isPending}>
          Run report
        </Button>
      </form>
      {chosen && <p className="mt-2 text-sm text-muted">{chosen.explain}</p>}
      {run.isError && <ErrorNote>{errorText(run.error)}</ErrorNote>}
      {run.data && (
        <div className="mt-4">
          <ResultTable caption={run.data.title} columns={run.data.columns} rows={run.data.rows} />
        </div>
      )}
    </section>
  );
}

/** Workload signals of my direct reports: numbers with their usual range and time window, no labels (also on the manager dashboard). */
export function Workload() {
  const query = useQuery({
    queryKey: ['insights', 'workload'],
    queryFn: () => api<{ results: { employee: { id: string; name: string }; signals: Signal[] }[]; note: string }>('/insights/workload'),
  });
  if (query.isPending) return null;
  if (query.isError) return <ErrorNote onRetry={() => void query.refetch()}>We could not load the workload signals.</ErrorNote>;
  return (
    <section aria-labelledby="workload-heading" className="mb-6">
      <h2 id="workload-heading" className="mb-1 font-display text-xl font-semibold text-ink">
        Workload signals
      </h2>
      <p className="mb-3 text-sm text-ink-soft">{query.data.note}</p>
      <ResultTable
        caption="Workload signals for my direct reports"
        columns={['Person', 'Overtime (last 3 months)', 'Long days in a row', 'Months since leave', 'Late logouts (30 days)']}
        rows={query.data.results.map((row) => [
          row.employee.name,
          ...row.signals.map((s) => `${s.value}${s.outside ? ' (above the usual ' + s.usual_range + ')' : ''}`),
        ])}
      />
    </section>
  );
}

function PendingBox() {
  const query = useQuery({ queryKey: ['insights', 'pending'], queryFn: () => api<Pending>('/insights/pending') });
  if (!query.data) return null;
  const p = query.data;
  return (
    <section aria-labelledby="pending-heading" className="mb-6">
      <h2 id="pending-heading" className="mb-2 font-display text-xl font-semibold text-ink">
        Waiting for you
      </h2>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {PENDING_LABELS.map(([key, label]) => (
          <li key={key} className="glass rounded-xl2 p-4">
            <Link to={p.links[key]} className="font-semibold text-ink hover:text-primary-strong">
              {label}
            </Link>
            <p className="font-display text-2xl font-semibold text-ink">{p[key]}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Prompt 11: manager insights over the person's own direct reports. */
export function TeamInsightsPage() {
  useDocumentTitle('Team insights');
  return (
    <>
      <PageHeader
        title="Team insights"
        intro="Approved reports, workload numbers with their usual ranges and what is waiting for you: your direct reports only. Nothing here labels a person or acts on its own."
      />
      <PendingBox />
      <Reports />
      <Workload />
    </>
  );
}
