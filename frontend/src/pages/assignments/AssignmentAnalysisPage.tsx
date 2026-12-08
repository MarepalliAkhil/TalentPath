import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { FitBadge, ReasonChips } from '@/components/fit';
import { Button, ErrorNote, PageHeader, PageLoader, StatTile, SuccessNote, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText, useMoveMutation } from '@/lib/pipeline';
import type { AnalysisQuestion, AssignmentAnalysis } from '@/lib/types';

function minutes(seconds: number | null) {
  if (seconds === null) return '—';
  const m = Math.floor(seconds / 60);
  return m ? `${m} min ${seconds % 60} s` : `${seconds} s`;
}

function given(q: AnalysisQuestion): string {
  const a = q.answer_given;
  if (a === null || a === undefined || a === '') return 'No answer';
  if (typeof a === 'number') return q.options?.[a] ?? String(a);
  if (Array.isArray(a)) return a.map((i) => q.options?.[i] ?? String(i)).join(', ') || 'No answer';
  return a;
}

/** Section bars with their numbers written out (the bar is decoration; the text is the data). */
function SectionBars({ sections }: { sections: AssignmentAnalysis['sections'] }) {
  return (
    <ul className="flex flex-col gap-3" aria-label="Score by section">
      {sections.map((s) => (
        <li key={s.section}>
          <div className="flex justify-between text-sm">
            <span className="font-semibold text-ink">{s.section}</span>
            <span className="text-ink-soft">
              {s.score} / {s.max} ({s.percent}%)
            </span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-ink/10" aria-hidden="true">
            <div className="h-2 rounded-full bg-lime ring-1 ring-midnight/20" style={{ width: `${Math.min(100, s.percent)}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One candidate's assignment: score, sections, time per question, rank, signals and the review (Prompt 2). */
export function AssignmentAnalysisPage() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const data = useQuery({
    queryKey: ['assignment-analysis', id],
    queryFn: () => api<AssignmentAnalysis>(`/applications/${id}/assignment`),
  });
  useDocumentTitle('Assignment analysis');
  const [marks, setMarks] = useState<Record<string, string>>({});
  const [asking, setAsking] = useState(false);
  const [moved, setMoved] = useState(false);
  const review = useMutation({
    mutationFn: () =>
      api<AssignmentAnalysis>(`/applications/${id}/assignment/review`, {
        method: 'POST',
        body: {
          marks: Object.fromEntries(
            Object.entries(marks)
              .filter(([, v]) => v !== '')
              .map(([k, v]) => [k, Number(v)]),
          ),
        },
      }),
    onSuccess: (next) => {
      client.setQueryData(['assignment-analysis', id], next);
      setMarks({});
    },
  });
  const move = useMoveMutation(data.data?.job.id ?? '');

  if (data.isPending) return <PageLoader />;
  if (data.isError || !data.data) return <ErrorNote>{data.error ? errorText(data.error) : 'We could not load this assignment.'}</ErrorNote>;
  const a = data.data;
  const textQuestions = a.questions.filter((q) => q.kind === 'short' || q.kind === 'code');
  return (
    <>
      <PageHeader
        title={`Assignment: ${a.candidate}`}
        intro={`${a.job.title} · ${a.attempt.template} · ${a.attempt.status_label}${a.attempt.auto_submitted ? ' (submitted automatically when time ran out)' : ''}`}
        actions={
          <Link to={`/recruiter/jobs/${a.job.id}/assignment`} className="text-sm font-semibold text-primary-strong underline">
            All results for this job
          </Link>
        }
      />
      {moved && <SuccessNote>Moved to Technical interview. HIRA offers interview slots now.</SuccessNote>}
      <div className="mb-6 grid gap-3 sm:grid-cols-4">
        <StatTile label="Score" value={a.score === null ? '—' : `${a.score} / ${a.max_score}`} />
        <StatTile label="Percentage" value={a.percent === null ? '—' : `${a.percent}%`} />
        <StatTile label={`Rank of ${a.comparison.submitted}`} value={a.comparison.rank ?? '—'} />
        <StatTile label="Percentile" value={a.comparison.percentile === null ? 'n/a' : `${a.comparison.percentile}`} />
      </div>
      <p className={`mb-4 rounded-xl px-4 py-3 text-sm ${a.passed ? 'bg-success-soft text-success' : 'bg-canvas-deep text-ink-soft'}`}>
        {a.passed ? `Above the pass mark of ${a.pass_percent}%.` : `Below the pass mark of ${a.pass_percent}%.`}
        {a.pending_review > 0 && ` ${a.pending_review} short or code answers wait for your review: the total can still change.`}
      </p>
      {a.can_move && (
        <Button className="mb-6" onClick={() => setAsking(true)}>
          Move to Technical interview
        </Button>
      )}
      {move.isError && <ErrorNote>{errorText(move.error)}</ErrorNote>}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="glass rounded-xl2 p-5" aria-labelledby="sections-heading">
          <h2 id="sections-heading" className="mb-3 font-display text-lg font-semibold text-ink">
            By section
          </h2>
          <SectionBars sections={a.sections} />
        </section>
        <section className="glass rounded-xl2 p-5" aria-labelledby="signals-heading">
          <h2 id="signals-heading" className="mb-3 font-display text-lg font-semibold text-ink">
            Integrity signals
          </h2>
          <dl className="grid grid-cols-3 gap-3 text-sm">
            <div>
              <dt className="text-muted">Time taken</dt>
              <dd className="font-semibold text-ink">{minutes(a.signals.time_taken_seconds)}</dd>
            </div>
            <div>
              <dt className="text-muted">Tab switches</dt>
              <dd className="font-semibold text-ink">{a.signals.tab_switches}</dd>
            </div>
            <div>
              <dt className="text-muted">Paste events</dt>
              <dd className="font-semibold text-ink">{a.signals.paste_events}</dd>
            </div>
          </dl>
          <p className="mt-3 text-xs text-muted">{a.signals.note}</p>
        </section>
      </div>

      <section className="glass mt-6 rounded-xl2 p-5" aria-labelledby="fit-heading">
        <h2 id="fit-heading" className="mb-3 flex items-center gap-2 font-display text-lg font-semibold text-ink">
          Fit score from the resume <FitBadge fit={a.fit} size="sm" />
        </h2>
        {a.fit ? <ReasonChips chips={a.fit.explanation.chips} /> : <p className="text-sm text-muted">Not scored yet.</p>}
        <p className="mt-2 text-xs text-muted">The fit score and the assignment are separate: neither changes the other.</p>
      </section>

      <section className="mt-6" aria-labelledby="questions-heading">
        <h2 id="questions-heading" className="mb-3 font-display text-lg font-semibold text-ink">
          Answers and time per question
        </h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            review.mutate();
          }}
          className="flex flex-col gap-3"
        >
          <ol className="flex flex-col gap-3">
            {a.questions.map((q, i) => (
              <li key={q.id} className={`glass rounded-xl2 p-4 text-sm ${q.needs_review ? 'ring-2 ring-warning/50' : ''}`}>
                <p className="font-semibold text-ink">
                  {i + 1}. {q.prompt}
                </p>
                <p className="text-xs text-muted">
                  {q.section} · {minutes(q.seconds)}
                  {q.pastes ? ` · ${q.pastes} paste${q.pastes > 1 ? 's' : ''}` : ''}
                </p>
                <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-canvas p-2 font-sans text-ink-soft">{given(q)}</pre>
                {(q.kind === 'mcq' || q.kind === 'msq') && q.answer && (
                  <p className="mt-1 text-xs text-muted">Correct: {q.answer.map((x) => q.options?.[x]).join(', ')}</p>
                )}
                {q.keywords && (
                  <p className="mt-1 text-xs text-muted">
                    Keywords found: {q.keywords_found.join(', ') || 'none'}
                    {q.keywords_missing.length > 0 && ` · missing: ${q.keywords_missing.join(', ')}`}
                  </p>
                )}
                <p className="mt-1 font-semibold text-ink">
                  {q.final_marks} / {q.marks} marks
                  {q.reviewed ? ' (your review)' : q.kind === 'short' || q.kind === 'code' ? ` (automatic: ${q.auto_marks})` : ''}
                </p>
                {a.can_review && (q.kind === 'short' || q.kind === 'code') && (
                  <div className="mt-2 max-w-48">
                    <TextField
                      label={`Your mark for question ${i + 1}`}
                      type="number"
                      min={0}
                      max={q.marks}
                      step={0.5}
                      value={marks[q.id] ?? ''}
                      onChange={(e) => setMarks((m) => ({ ...m, [q.id]: e.target.value }))}
                    />
                  </div>
                )}
              </li>
            ))}
          </ol>
          {a.can_review && textQuestions.length > 0 && (
            <div>
              {review.isError && <ErrorNote>{errorText(review.error)}</ErrorNote>}
              {review.isSuccess && <SuccessNote>Marks saved. The total is updated.</SuccessNote>}
              <Button type="submit" disabled={review.isPending || Object.values(marks).every((v) => v === '')}>
                Save my marks
              </Button>
            </div>
          )}
        </form>
      </section>
      <p className="mt-4 text-xs text-muted">
        Window {a.attempt.window_label}
        {a.attempt.submitted_at ? ` · submitted ${formatDate(a.attempt.submitted_at)}` : ''}
      </p>
      {asking && (
        <ConfirmDialog
          title={`Move ${a.candidate} to the technical interview?`}
          busy={move.isPending}
          onCancel={() => setAsking(false)}
          onConfirm={() =>
            move.mutate(
              { id: a.application, status: 'technical' },
              {
                onSuccess: () => {
                  setAsking(false);
                  setMoved(true);
                  void client.invalidateQueries({ queryKey: ['assignment-analysis', id] });
                },
                onError: () => setAsking(false),
              },
            )
          }
        >
          They get an email and a notification, and HIRA schedules the interview.
        </ConfirmDialog>
      )}
    </>
  );
}
