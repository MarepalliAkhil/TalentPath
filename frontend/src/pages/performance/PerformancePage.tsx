import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Dialog } from '@/components/Dialog';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, StatusBadge, SuccessNote, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { Goal, GoalDraft, PerformanceOverview, ReviewRow } from '@/lib/performance';
import { errorText } from '@/lib/pipeline';

function GoalList({ goals, ownProgress }: { goals: Goal[]; ownProgress: boolean }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: ({ id, progress }: { id: string; progress: number }) =>
      api(`/performance/goals/${id}`, { method: 'PATCH', body: { progress } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['performance'] }),
  });
  if (!goals.length) return <p className="text-sm text-ink-soft">No goals for this cycle yet.</p>;
  return (
    <ul className="divide-y divide-ink/10 text-sm">
      {goals.map((g) => (
        <li key={g.id} className="py-2">
          <p className="font-semibold text-ink">
            {g.title}{' '}
            <span className="font-normal text-muted">
              · weight {g.weight} % · due {formatDate(g.due_on)}
            </span>
          </p>
          <p className="text-ink-soft">
            Measure: {g.measure}. Target: {g.target}.
          </p>
          {ownProgress ? (
            <label className="mt-1 flex items-center gap-2 text-ink-soft">
              Progress
              <input
                type="number"
                min={0}
                max={100}
                defaultValue={g.progress}
                aria-label={`Progress for ${g.title}, percent`}
                className="w-20 rounded-lg border border-ink/20 px-2 py-1"
                onBlur={(e) => {
                  const value = Number(e.target.value);
                  if (value !== g.progress) save.mutate({ id: g.id, progress: value });
                }}
              />
              %
            </label>
          ) : (
            <p className="text-ink-soft">Progress {g.progress} %</p>
          )}
        </li>
      ))}
    </ul>
  );
}

function GoalForm({ employee, cycle, onClose }: { employee: { id: string; name: string }; cycle: string; onClose: () => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState<GoalDraft>({ title: '', measure: '', target: '', weight: 20, due_on: '' });
  const [drafts, setDrafts] = useState<GoalDraft[]>([]);
  const [note, setNote] = useState('');
  const suggest = useMutation({
    mutationFn: () =>
      api<{ drafts: GoalDraft[]; ai_generated: boolean; note: string }>('/performance/goals/suggest', {
        method: 'POST',
        body: { employee: employee.id },
      }),
    onSuccess: (d) => {
      setDrafts(d.drafts);
      setNote(d.ai_generated ? `Drafted by HIRA (AI). ${d.note}` : d.note);
    },
  });
  const save = useMutation({
    mutationFn: () => api('/performance/goals', { method: 'POST', body: { ...form, employee: employee.id, cycle } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['performance'] });
      onClose();
    },
  });
  const set = (k: keyof GoalDraft, v: string) => setForm({ ...form, [k]: k === 'weight' ? Number(v) : v });
  return (
    <Dialog title={`Add a goal for ${employee.name}`} onClose={onClose}>
      <div className="flex flex-col gap-3">
        <Button variant="secondary" className="self-start" onClick={() => suggest.mutate()} disabled={suggest.isPending}>
          {suggest.isPending ? 'Drafting…' : 'Suggest SMART goals with HIRA'}
        </Button>
        {note && <p className="text-sm text-ink-soft">{note}</p>}
        {drafts.length > 0 && (
          <ul className="flex flex-col gap-1 text-sm" aria-label="Suggestions from HIRA">
            {drafts.map((d) => (
              <li key={d.title}>
                <button type="button" className="text-left font-semibold text-primary-strong underline" onClick={() => setForm(d)}>
                  Use: {d.title}
                </button>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <TextField label="Goal" value={form.title} onChange={(e) => set('title', e.target.value)} required />
          <TextField label="How it is measured" value={form.measure} onChange={(e) => set('measure', e.target.value)} required />
          <TextField label="Target" value={form.target} onChange={(e) => set('target', e.target.value)} required />
          <TextField
            label="Weight (%)"
            type="number"
            min={1}
            max={100}
            value={String(form.weight)}
            onChange={(e) => set('weight', e.target.value)}
          />
          <TextField label="Due date" type="date" value={form.due_on} onChange={(e) => set('due_on', e.target.value)} />
          {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
          <div className="flex gap-2">
            <Button type="submit" disabled={save.isPending}>
              Save goal
            </Button>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </form>
      </div>
    </Dialog>
  );
}

function Rows({ rows, cycle, addGoals }: { rows: ReviewRow[]; cycle?: string; addGoals?: boolean }) {
  const [adding, setAdding] = useState<ReviewRow | null>(null);
  return (
    <>
      <ul className="flex flex-col gap-2">
        {rows.map((r) => (
          <li key={r.id} className="glass flex flex-wrap items-center justify-between gap-2 rounded-xl2 p-4 text-sm">
            <span>
              <Link to={`/performance/reviews/${r.id}`} className="font-semibold text-ink hover:text-primary-strong">
                {r.employee.name}
              </Link>
              <span className="block text-muted">
                {r.cycle} · {r.goals} goals · weights {r.weights_total} % · progress {r.progress} %
              </span>
            </span>
            <span className="flex items-center gap-2">
              <StatusBadge status={r.status === 'approved' ? 'offer' : 'applied'} label={r.status_label} />
              {addGoals && cycle && r.status !== 'approved' && r.status !== 'manager_done' && (
                <Button variant="ghost" className="min-h-9 px-3" onClick={() => setAdding(r)}>
                  Add goal<span className="sr-only"> for {r.employee.name}</span>
                </Button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {adding && cycle && <GoalForm employee={adding.employee} cycle={cycle} onClose={() => setAdding(null)} />}
    </>
  );
}

function NewCycle() {
  const client = useQueryClient();
  const [start, setStart] = useState('');
  const create = useMutation({
    mutationFn: () => api('/performance/cycles', { method: 'POST', body: { starts_on: start } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['performance'] }),
  });
  return (
    <form
      className="glass mb-6 flex flex-wrap items-end gap-3 rounded-xl2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <TextField
        label="Open a review cycle starting"
        type="date"
        value={start}
        onChange={(e) => setStart(e.target.value)}
        hint="The quarter of this date; self-reviews due 7 days after it ends, managers' 14 days after."
      />
      <Button type="submit" disabled={!start || create.isPending}>
        Open cycle
      </Button>
      {create.isError && <ErrorNote>{errorText(create.error)}</ErrorNote>}
      {create.isSuccess && <SuccessNote>Cycle opened.</SuccessNote>}
    </form>
  );
}

/** Prompt 11: goals and quarterly reviews. The manager rates; HR calibrates and approves; the employee
 * sees the final review after HR's approval. HIRA drafts goals and comments, never a rating. */
export function PerformancePage() {
  useDocumentTitle('Performance');
  const query = useQuery({ queryKey: ['performance'], queryFn: () => api<PerformanceOverview>('/performance') });
  if (query.isPending) return <PageLoader />;
  if (query.isError) return <ErrorNote onRetry={() => void query.refetch()}>We could not load performance.</ErrorNote>;
  const d = query.data;
  return (
    <>
      <PageHeader
        title="Performance"
        intro="Goals and quarterly reviews. Your manager rates, HR calibrates and approves, and you see the final review once HR has approved it."
      />
      {d.is_hr && <NewCycle />}
      {!d.cycle ? (
        <EmptyState title="No review cycle yet">HR opens a cycle for each quarter.</EmptyState>
      ) : (
        <p className="mb-4 text-sm text-ink-soft">
          {d.cycle.name}: {formatDate(d.cycle.starts_on)} to {formatDate(d.cycle.ends_on)}. Self-review due{' '}
          {formatDate(d.cycle.self_review_due)}, manager review due {formatDate(d.cycle.manager_review_due)}.
        </p>
      )}
      {d.mine && (
        <section aria-labelledby="mine-heading" className="glass mb-6 rounded-xl2 p-5">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 id="mine-heading" className="font-display text-xl font-semibold text-ink">
              My goals
            </h2>
            <Link to={`/performance/reviews/${d.mine.id}`} className="text-sm font-semibold text-primary-strong underline">
              My review ({d.mine.status_label})
            </Link>
          </div>
          <GoalList goals={d.mine.goals} ownProgress={d.mine.status !== 'approved' && d.mine.status !== 'manager_done'} />
        </section>
      )}
      {d.team.length > 0 && (
        <section aria-labelledby="team-heading" className="mb-6">
          <h2 id="team-heading" className="mb-3 font-display text-xl font-semibold text-ink">
            My team
          </h2>
          <Rows rows={d.team} cycle={d.cycle?.id} addGoals />
        </section>
      )}
      {d.is_hr && (
        <section aria-labelledby="hr-heading" className="mb-6">
          <h2 id="hr-heading" className="mb-3 font-display text-xl font-semibold text-ink">
            Waiting for HR calibration
          </h2>
          {d.hr_queue.length ? <Rows rows={d.hr_queue} /> : <EmptyState title="No reviews are waiting for HR" />}
        </section>
      )}
    </>
  );
}
