import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ResultTable } from '@/components/ResultTable';
import { Button, ErrorNote, PageHeader, PageLoader, SelectField, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import type { AdminReportInfo, AdminReportResult } from '@/lib/performance';
import { errorText } from '@/lib/pipeline';

/** Prompt 11: the admin audit agent's approved report templates (also what HIRA runs for admin). */
export function AdminReportsPage() {
  useDocumentTitle('Admin reports');
  const list = useQuery({ queryKey: ['admin', 'reports'], queryFn: () => api<{ results: AdminReportInfo[] }>('/admin/reports') });
  const [report, setReport] = useState('');
  const [days, setDays] = useState('');
  const run = useMutation({
    mutationFn: () => api<AdminReportResult>('/admin/reports', { method: 'POST', body: { report, params: days ? { days } : {} } }),
  });
  if (list.isPending) return <PageLoader />;
  if (list.isError) return <ErrorNote onRetry={() => void list.refetch()}>We could not load the reports.</ErrorNote>;
  const chosen = list.data.results.find((r) => r.id === report);
  return (
    <>
      <PageHeader
        title="Admin reports"
        intro="Approved audit templates: role changes, failed sign-ins, inactive users, AI cost, failed emails, the access review and payroll monitoring. Every run is audited; no pay, passwords or documents are shown."
      />
      <form
        className="glass mb-6 flex flex-wrap items-end gap-3 rounded-xl2 p-5"
        onSubmit={(e) => {
          e.preventDefault();
          run.mutate();
        }}
      >
        <SelectField label="Report" value={report} onChange={(e) => setReport(e.target.value)}>
          <option value="">Choose a report</option>
          {list.data.results.map((r) => (
            <option key={r.id} value={r.id}>
              {r.title}
            </option>
          ))}
        </SelectField>
        {chosen?.takes_days && (
          <TextField label="Days back" type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} />
        )}
        <Button type="submit" disabled={!report || run.isPending}>
          Run report
        </Button>
      </form>
      {run.isError && <ErrorNote>{errorText(run.error)}</ErrorNote>}
      {run.data && (
        <section aria-labelledby="result-heading">
          <h2 id="result-heading" className="mb-2 font-display text-xl font-semibold text-ink">
            {run.data.title} ({run.data.count})
          </h2>
          <ResultTable caption={run.data.title} columns={run.data.columns} rows={run.data.rows} />
        </section>
      )}
    </>
  );
}
