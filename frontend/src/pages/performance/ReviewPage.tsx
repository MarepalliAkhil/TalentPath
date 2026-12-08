import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Button, ErrorNote, PageHeader, PageLoader, SelectField, StatusBadge, SuccessNote, TextAreaField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { Review } from '@/lib/performance';
import { errorText } from '@/lib/pipeline';

const RATINGS = [
  { value: '', label: 'Choose' },
  { value: '5', label: '5: far above expectations' },
  { value: '4', label: '4: above expectations' },
  { value: '3', label: '3: meets expectations' },
  { value: '2', label: '2: partly meets' },
  { value: '1', label: '1: does not meet' },
];

function Options({ items }: { items: { value: string; label: string }[] }) {
  return (
    <>
      {items.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </>
  );
}

function SelfReview({ review, onSaved }: { review: Review; onSaved: (r: Review) => void }) {
  const [text, setText] = useState(review.self_review);
  const save = useMutation({
    mutationFn: () => api<Review>(`/performance/reviews/${review.id}/self`, { method: 'POST', body: { self_review: text } }),
    onSuccess: onSaved,
  });
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextAreaField
        label="My self-review"
        rows={5}
        value={text}
        onChange={(e) => setText(e.target.value)}
        hint="At least 20 characters."
      />
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
      {save.isSuccess && <SuccessNote>Saved and sent to your manager.</SuccessNote>}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        Submit self-review
      </Button>
    </form>
  );
}

function ManagerForm({ review, onSaved }: { review: Review; onSaved: (r: Review) => void }) {
  const [ratings, setRatings] = useState<Record<string, string>>({});
  const [overall, setOverall] = useState('');
  const [comment, setComment] = useState(review.manager_part?.comment ?? '');
  const [notes, setNotes] = useState(review.manager_part?.notes ?? '');
  const [aiNote, setAiNote] = useState('');
  const [sure, setSure] = useState(false);
  const draft = useMutation({
    mutationFn: async () => {
      await api(`/performance/reviews/${review.id}/manager`, { method: 'PATCH', body: { notes } });
      return api<{ comment: string; ai_generated: boolean; note: string }>(`/performance/reviews/${review.id}/draft-comment`, {
        method: 'POST',
        body: {},
      });
    },
    onSuccess: (d) => {
      setComment(d.comment);
      setAiNote(d.ai_generated ? `Drafted by HIRA (AI). ${d.note}` : d.note);
    },
  });
  const submit = useMutation({
    mutationFn: () =>
      api<Review>(`/performance/reviews/${review.id}/manager`, {
        method: 'POST',
        body: {
          ratings: Object.fromEntries(review.goals.map((g) => [g.id, { rating: ratings[g.id] }])),
          overall_rating: overall,
          comment,
          comment_ai_drafted: Boolean(aiNote),
          confirm: true,
        },
      }),
    onSuccess: (r) => {
      setSure(false);
      onSaved(r);
    },
    onError: () => setSure(false),
  });
  const ready = review.goals.every((g) => ratings[g.id]) && overall && comment.trim().length >= 10 && review.weights_total === 100;
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setSure(true);
      }}
    >
      {review.weights_total !== 100 && <ErrorNote>Goal weights add up to {review.weights_total} %; make them 100 % first.</ErrorNote>}
      {review.goals.map((g) => (
        <SelectField
          key={g.id}
          label={`Rating: ${g.title}`}
          value={ratings[g.id] ?? ''}
          onChange={(e) => setRatings({ ...ratings, [g.id]: e.target.value })}
        >
          <Options items={RATINGS} />
        </SelectField>
      ))}
      <SelectField label="Overall rating" value={overall} onChange={(e) => setOverall(e.target.value)}>
        <Options items={RATINGS} />
      </SelectField>
      <TextAreaField
        label="Private notes (you and HR only)"
        rows={3}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        hint="HIRA can use them for the comment draft. The employee never sees them."
      />
      <Button variant="secondary" className="self-start" onClick={() => draft.mutate()} disabled={draft.isPending}>
        {draft.isPending ? 'Drafting…' : 'Draft the comment with HIRA'}
      </Button>
      {aiNote && <p className="text-sm font-semibold text-ink">{aiNote}</p>}
      {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
      <TextAreaField label="Comment for the employee" rows={5} value={comment} onChange={(e) => setComment(e.target.value)} />
      {submit.isError && <ErrorNote>{errorText(submit.error)}</ErrorNote>}
      <Button type="submit" className="self-start" disabled={!ready}>
        Submit to HR
      </Button>
      {sure && (
        <ConfirmDialog
          title="Submit this review to HR?"
          busy={submit.isPending}
          onCancel={() => setSure(false)}
          onConfirm={() => submit.mutate()}
        >
          HR calibrates and approves it; the employee sees it after that. The ratings are yours: HIRA does not rate.
        </ConfirmDialog>
      )}
    </form>
  );
}

function HrDecision({ review, onSaved }: { review: Review; onSaved: (r: Review) => void }) {
  const [final, setFinal] = useState('');
  const [note, setNote] = useState('');
  const [asking, setAsking] = useState<'approve' | 'return' | null>(null);
  const decide = useMutation({
    mutationFn: () =>
      api<Review>(`/performance/reviews/${review.id}/hr-decision`, {
        method: 'POST',
        body: { decision: asking, final_rating: final, note, confirm: true },
      }),
    onSuccess: (r) => {
      setAsking(null);
      onSaved(r);
    },
    onError: () => setAsking(null),
  });
  return (
    <div className="flex flex-col gap-3">
      <SelectField label="Calibrated rating (leave as is to keep the manager's)" value={final} onChange={(e) => setFinal(e.target.value)}>
        <Options items={[{ value: '', label: `Keep ${review.manager_part?.overall_rating ?? ''}` }, ...RATINGS.slice(1)]} />
      </SelectField>
      <TextAreaField
        label="HR note"
        rows={3}
        value={note}
        onChange={(e) => setNote(e.target.value)}
        hint="Needed when you change the rating or return the review."
      />
      {decide.isError && <ErrorNote>{errorText(decide.error)}</ErrorNote>}
      <div className="flex gap-2">
        <Button onClick={() => setAsking('approve')}>Approve</Button>
        <Button variant="ghost" onClick={() => setAsking('return')}>
          Return to the manager
        </Button>
      </div>
      {asking && (
        <ConfirmDialog
          title={asking === 'approve' ? 'Approve this review?' : 'Return this review to the manager?'}
          busy={decide.isPending}
          onCancel={() => setAsking(null)}
          onConfirm={() => decide.mutate()}
        >
          {asking === 'approve'
            ? 'The employee can read it now. A bonus, if the rating earns one, is added by the payroll rules next month.'
            : 'The manager is told why and can change the review.'}
        </ConfirmDialog>
      )}
    </div>
  );
}

export function ReviewPage() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['performance', 'review', id], queryFn: () => api<Review>(`/performance/reviews/${id}`) });
  useDocumentTitle('Review');
  if (query.isPending) return <PageLoader />;
  if (query.isError) return <ErrorNote>{errorText(query.error)}</ErrorNote>;
  const r = query.data;
  const saved = (data: Review) => {
    client.setQueryData(['performance', 'review', id], data);
    void client.invalidateQueries({ queryKey: ['performance'] });
  };
  const m = r.manager_part;
  return (
    <>
      <PageHeader
        title={`Review: ${r.employee.name}`}
        intro={`${r.cycle.name} · ${r.employee.designation}`}
        actions={
          <Link to="/performance" className="text-sm font-semibold text-primary-strong underline">
            Performance
          </Link>
        }
      />
      <div className="mb-4 flex items-center gap-2">
        <StatusBadge status={r.status === 'approved' ? 'offer' : 'applied'} label={r.status_label} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="glass rounded-xl2 p-5" aria-labelledby="goals-heading">
          <h2 id="goals-heading" className="mb-2 font-display text-xl font-semibold text-ink">
            Goals
          </h2>
          <ul className="divide-y divide-ink/10 text-sm">
            {r.goals.map((g) => (
              <li key={g.id} className="py-2">
                <p className="font-semibold text-ink">
                  {g.title} <span className="font-normal text-muted">· {g.weight} %</span>
                </p>
                <p className="text-ink-soft">
                  Target {g.target}; progress {g.progress} %{m?.ratings[g.id] ? `; rating ${m.ratings[g.id].rating} of 5` : ''}
                </p>
              </li>
            ))}
          </ul>
        </section>
        <section className="glass rounded-xl2 p-5" aria-labelledby="self-heading">
          <h2 id="self-heading" className="mb-2 font-display text-xl font-semibold text-ink">
            Self-review
          </h2>
          {r.can_self_review ? (
            <SelfReview review={r} onSaved={saved} />
          ) : (
            <p className="whitespace-pre-line text-sm text-ink-soft">{r.self_review || 'Not written yet.'}</p>
          )}
        </section>
      </div>
      <section className="glass mt-6 rounded-xl2 p-5" aria-labelledby="manager-heading">
        <h2 id="manager-heading" className="mb-2 font-display text-xl font-semibold text-ink">
          Manager's review
        </h2>
        {m?.returned_reason && r.status === 'returned' && <ErrorNote>HR returned it: {m.returned_reason}</ErrorNote>}
        {r.can_manager_review ? (
          <ManagerForm review={r} onSaved={saved} />
        ) : m ? (
          <div className="text-sm">
            <p className="font-semibold text-ink">
              Overall rating: {m.rating ?? '–'} of 5
              {m.final_rating && m.final_rating !== m.overall_rating ? ` (calibrated by HR from ${m.overall_rating})` : ''}
            </p>
            <p className="mt-1 whitespace-pre-line text-ink-soft">{m.comment}</p>
            {m.approved_by && (
              <p className="mt-1 text-muted">
                Approved by {m.approved_by} on {formatDate(m.approved_at ?? '')}
              </p>
            )}
          </div>
        ) : (
          <p className="text-sm text-ink-soft">You see your manager's review here once HR has approved it.</p>
        )}
        {r.can_approve && (
          <div className="mt-4 border-t border-ink/10 pt-4">
            <HrDecision review={r} onSaved={saved} />
          </div>
        )}
      </section>
    </>
  );
}
