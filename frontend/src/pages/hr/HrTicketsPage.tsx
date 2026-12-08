import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, StatusBadge, SuccessNote, TextAreaField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';

export interface HrTicket {
  id: string;
  subject: string;
  question: string;
  status: 'open' | 'answered';
  status_label: string;
  answer: string;
  answered_by: string | null;
  answered_at: string | null;
  created_at: string;
  asked_by?: { name: string; role: string };
}

function AnswerForm({ ticket }: { ticket: HrTicket }) {
  const client = useQueryClient();
  const [answer, setAnswer] = useState('');
  const [sure, setSure] = useState(false);
  const send = useMutation({
    mutationFn: () => api(`/hr/tickets/${ticket.id}/answer`, { method: 'POST', body: { answer, confirm: true } }),
    onSuccess: () => {
      setSure(false);
      void client.invalidateQueries({ queryKey: ['hr-tickets'] });
    },
    onError: () => setSure(false),
  });
  return (
    <form
      className="mt-3 flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        setSure(true);
      }}
    >
      <TextAreaField
        label={`Answer to ${ticket.asked_by?.name ?? 'this person'}`}
        rows={3}
        value={answer}
        onChange={(e) => setAnswer(e.target.value)}
      />
      {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
      <Button type="submit" className="self-start" disabled={answer.trim().length < 5}>
        Send the answer
      </Button>
      {sure && (
        <ConfirmDialog title="Send this answer?" busy={send.isPending} onCancel={() => setSure(false)} onConfirm={() => send.mutate()}>
          {ticket.asked_by?.name ?? 'They'} get a notification and an email.
        </ConfirmDialog>
      )}
    </form>
  );
}

function AskForm() {
  const client = useQueryClient();
  const [question, setQuestion] = useState('');
  const ask = useMutation({
    mutationFn: () => api('/hr/tickets', { method: 'POST', body: { question } }),
    onSuccess: () => {
      setQuestion('');
      void client.invalidateQueries({ queryKey: ['hr-tickets'] });
    },
  });
  return (
    <form
      className="glass mb-6 flex flex-col gap-3 rounded-xl2 p-5"
      onSubmit={(e) => {
        e.preventDefault();
        ask.mutate();
      }}
    >
      <TextAreaField
        label="Your question for HR"
        rows={3}
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        hint="For anything the handbook does not answer. HR replies here and by email."
      />
      {ask.isError && <ErrorNote>{errorText(ask.error)}</ErrorNote>}
      {ask.isSuccess && <SuccessNote>Sent to HR.</SuccessNote>}
      <Button type="submit" className="self-start" disabled={ask.isPending || question.trim().length < 10}>
        {ask.isPending ? 'Sending…' : 'Send to HR'}
      </Button>
    </form>
  );
}

/** Prompt 10: questions for HR. HIRA raises one only after the person confirms its card. */
export function HrTicketsPage() {
  useDocumentTitle('Questions for HR');
  const { user } = useAuth();
  const isHr = user?.role === 'hr';
  const [view, setView] = useState<'all' | 'mine'>(isHr ? 'all' : 'mine');
  const path = view === 'all' ? '/hr/tickets/all' : '/hr/tickets';
  const query = useQuery({ queryKey: ['hr-tickets', view], queryFn: () => api<{ results: HrTicket[] }>(path) });
  return (
    <>
      <PageHeader
        title="Questions for HR"
        intro={isHr ? 'Questions people sent when the handbook did not answer them.' : 'Ask HR anything the handbook does not cover.'}
      />
      {isHr && (
        <div role="tablist" aria-label="Which questions" className="mb-4 flex gap-2">
          {(['all', 'mine'] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={`min-h-10 rounded-full px-4 text-sm font-semibold ${view === v ? 'bg-ink text-white' : 'bg-white text-ink-soft'}`}
            >
              {v === 'all' ? 'Everyone' : 'Mine'}
            </button>
          ))}
        </div>
      )}
      {view === 'mine' && <AskForm />}
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorNote onRetry={() => void query.refetch()}>We could not load the questions.</ErrorNote>}
      {query.data && query.data.results.length === 0 && <EmptyState title="No questions yet" />}
      {query.data && query.data.results.length > 0 && (
        <ul className="flex flex-col gap-3">
          {query.data.results.map((t) => (
            <li key={t.id} className="glass rounded-xl2 p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-ink">{t.subject}</p>
                <StatusBadge status={t.status === 'open' ? 'applied' : 'offer'} label={t.status_label} />
              </div>
              <p className="text-muted">
                {t.asked_by ? `${t.asked_by.name} · ` : ''}
                {formatDate(t.created_at)}
              </p>
              {t.question !== t.subject && <p className="mt-1 text-ink-soft">{t.question}</p>}
              {t.answer && (
                <p className="mt-2 rounded-xl bg-canvas p-3 text-ink">
                  <span className="font-semibold">HR{t.answered_by ? ` (${t.answered_by})` : ''}:</span> {t.answer}
                </p>
              )}
              {view === 'all' && t.status === 'open' && <AnswerForm ticket={t} />}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
