import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, SelectField, StatusBadge, SuccessNote, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText, STAGE_LABELS, useMoveMutation } from '@/lib/pipeline';
import type { AssignmentResultRow, AssignmentTemplate, JobAssignmentData } from '@/lib/types';
import { JobViewTabs } from '../staff/JobApplicationsPage';

function TemplatePreview({ template }: { template: AssignmentTemplate }) {
  return (
    <details className="mt-3 rounded-xl bg-canvas p-3 text-sm">
      <summary className="cursor-pointer font-semibold text-ink">
        Preview the {template.question_count} questions ({template.total_marks} marks)
      </summary>
      <ol className="mt-2 list-decimal space-y-2 pl-5 text-ink-soft">
        {template.questions.map((q) => (
          <li key={q.id}>
            <span className="text-ink">{q.prompt}</span>{' '}
            <span className="text-muted">
              ({q.section},{' '}
              {q.kind === 'mcq' ? 'multiple choice' : q.kind === 'msq' ? 'multiple select' : q.kind === 'code' ? 'code' : 'short answer'},{' '}
              {q.marks} marks)
            </span>
            {q.keywords && <span className="block text-xs text-muted">Keywords checked: {q.keywords.join(', ')}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}

function Results({ jobId, rows, passPercent }: { jobId: string; rows: AssignmentResultRow[]; passPercent: number }) {
  const move = useMoveMutation(jobId);
  const client = useQueryClient();
  const [asking, setAsking] = useState<AssignmentResultRow | null>(null);
  const [done, setDone] = useState('');
  if (rows.length === 0) {
    return <EmptyState title="No assignments sent yet">Send one from a shortlisted candidate's details on the board.</EmptyState>;
  }
  return (
    <>
      {done && <SuccessNote>{done}</SuccessNote>}
      {move.isError && <ErrorNote>{errorText(move.error)}</ErrorNote>}
      <div className="glass overflow-x-auto rounded-xl2" role="region" aria-label="Assignment results" tabIndex={0}>
        <table className="w-full min-w-[640px] text-left text-sm">
          <caption className="sr-only">Assignment results for this job, best first. Pass mark {passPercent}%.</caption>
          <thead className="text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="px-4 py-3">Candidate</th>
              <th className="px-4 py-3">Score</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Signals</th>
              <th className="px-4 py-3">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.application} className={`border-t border-ink/10 ${r.passed ? 'bg-success-soft/50' : ''}`}>
                <td className="px-4 py-3 font-semibold text-ink">
                  {r.candidate}
                  <span className="block text-xs font-normal text-muted">{STAGE_LABELS[r.stage] ?? r.stage}</span>
                </td>
                <td className="px-4 py-3">
                  {r.percent === null ? '—' : `${r.percent}%`}
                  {r.passed && (
                    <span className="ml-2 rounded-full bg-success px-2 py-0.5 text-xs font-semibold text-white">Above pass mark</span>
                  )}
                  {r.pending_review > 0 && <span className="block text-xs text-warning">{r.pending_review} to review</span>}
                </td>
                <td className="px-4 py-3">
                  <StatusBadge status={r.attempt_status === 'submitted' ? 'offer' : 'applied'} label={r.attempt_status_label} />
                  {r.submitted_at && <span className="block text-xs text-muted">{formatDate(r.submitted_at)}</span>}
                </td>
                <td className="px-4 py-3 text-xs text-muted">
                  {r.tab_switches} tab switches · {r.paste_events} pastes
                </td>
                <td className="px-4 py-3">
                  <div className="flex flex-col items-start gap-1">
                    <Link
                      to={`/recruiter/applications/${r.application}/assignment`}
                      className="font-semibold text-primary-strong underline"
                    >
                      Analysis<span className="sr-only"> for {r.candidate}</span>
                    </Link>
                    {r.can_move && (
                      <Button variant={r.passed ? 'primary' : 'secondary'} className="min-h-9 px-3" onClick={() => setAsking(r)}>
                        Move to Technical interview<span className="sr-only"> ({r.candidate})</span>
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {asking && (
        <ConfirmDialog
          title={`Move ${asking.candidate} to the technical interview?`}
          busy={move.isPending}
          onCancel={() => setAsking(null)}
          onConfirm={() =>
            move.mutate(
              { id: asking.application, status: 'technical' },
              {
                onSuccess: () => {
                  setDone(`${asking.candidate} moved to Technical interview. HIRA offers interview slots now.`);
                  setAsking(null);
                  void client.invalidateQueries({ queryKey: ['job-assignment', jobId] });
                },
                onError: () => setAsking(null),
              },
            )
          }
        >
          {asking.passed
            ? 'They scored above the pass mark.'
            : 'They scored below the pass mark; you can still move them on if the review supports it.'}{' '}
          They get an email and a notification, and HIRA schedules the interview.
        </ConfirmDialog>
      )}
    </>
  );
}

/** Per job: the assignment template, length and pass mark, and every candidate's result (Prompt 2). */
export function AssignmentSetupPage() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const data = useQuery({ queryKey: ['job-assignment', id], queryFn: () => api<JobAssignmentData>(`/jobs/${id}/assignment`) });
  const canEdit = !!data.data?.can_edit;
  const templates = useQuery({
    queryKey: ['assignment-templates'],
    queryFn: () => api<{ results: AssignmentTemplate[] }>('/assignment-templates'),
    enabled: canEdit,
  });
  useDocumentTitle(data.data ? `Assignment · ${data.data.job.title}` : 'Assignment');
  const [templateId, setTemplateId] = useState('');
  const [minutes, setMinutes] = useState('30');
  const [pass, setPass] = useState('60');
  useEffect(() => {
    const c = data.data?.config;
    if (c) {
      setTemplateId(c.template.id);
      setMinutes(String(c.duration_minutes));
      setPass(String(c.pass_percent));
    }
  }, [data.data?.config]);
  const save = useMutation({
    mutationFn: () =>
      api(`/jobs/${id}/assignment`, {
        method: 'PUT',
        body: { template_id: templateId, duration_minutes: Number(minutes), pass_percent: Number(pass) },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['job-assignment', id] }),
  });

  if (data.isPending) return <PageLoader />;
  if (data.isError || !data.data) return <ErrorNote>We could not load this job's assignment.</ErrorNote>;
  const d = data.data;
  const chosen = templates.data?.results.find((t) => t.id === templateId) ?? d.config?.template;
  return (
    <>
      <PageHeader
        title={`Assignment · ${d.job.title}`}
        intro="Shortlisted candidates get one timed attempt from a single-use link. Choice questions are marked automatically; short and code answers are checked for keywords and wait for your review."
      />
      <JobViewTabs jobId={id} current="assignment" />
      <section className="glass mb-6 rounded-xl2 p-5" aria-labelledby="config-heading">
        <h2 id="config-heading" className="mb-3 font-display text-xl font-semibold text-ink">
          Template and pass mark
        </h2>
        {canEdit ? (
          <form
            className="grid gap-3 sm:grid-cols-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <SelectField label="Template" value={templateId} onChange={(e) => setTemplateId(e.target.value)} required>
              <option value="">Choose a template…</option>
              {(templates.data?.results ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.kind_label}, {t.question_count} questions)
                </option>
              ))}
            </SelectField>
            <TextField
              label="Minutes once started"
              type="number"
              min={10}
              max={120}
              value={minutes}
              onChange={(e) => setMinutes(e.target.value)}
            />
            <TextField label="Pass mark (%)" type="number" min={1} max={100} value={pass} onChange={(e) => setPass(e.target.value)} />
            <div className="sm:col-span-3">
              {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
              {save.isSuccess && <SuccessNote>Saved.</SuccessNote>}
              <Button type="submit" disabled={!templateId || save.isPending}>
                Save
              </Button>
            </div>
          </form>
        ) : d.config ? (
          <p className="text-sm text-ink-soft">
            {d.config.template.name}, {d.config.duration_minutes} minutes, pass mark {d.config.pass_percent}%.
          </p>
        ) : (
          <p className="text-sm text-muted">No template chosen yet.</p>
        )}
        {chosen && <TemplatePreview template={chosen} />}
      </section>
      <h2 className="mb-3 font-display text-xl font-semibold text-ink">Results</h2>
      <Results jobId={id} rows={d.results} passPercent={d.config?.pass_percent ?? 60} />
    </>
  );
}
