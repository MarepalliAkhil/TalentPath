import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Button, ErrorNote, PageLoader, SuccessNote, TextAreaField } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { useDocumentTitle, useNoIndex } from '@/lib/hooks';
import type { TakeAssignment, TakeQuestion } from '@/lib/types';

type Answer = number | number[] | string | null;
const SAVE_EVERY_MS = 15_000;

function keyFor(token: string) {
  return `tp-attempt-${token.slice(-24)}`;
}

function readKey(token: string): string {
  try {
    return sessionStorage.getItem(keyFor(token)) ?? '';
  } catch {
    return '';
  }
}

function formatLeft(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

function QuestionField({
  q,
  index,
  value,
  onChange,
  onFocus,
  onPaste,
}: {
  q: TakeQuestion;
  index: number;
  value: Answer;
  onChange: (v: Answer) => void;
  onFocus: () => void;
  onPaste: () => void;
}) {
  const legend = `${index + 1}. ${q.prompt}`;
  if (q.kind === 'mcq' || q.kind === 'msq') {
    const picks = Array.isArray(value) ? value : [];
    return (
      <fieldset className="glass rounded-xl2 p-4" onFocus={onFocus}>
        <legend className="mb-2 font-semibold text-ink">
          {legend}{' '}
          <span className="font-normal text-muted">
            ({q.marks} marks{q.kind === 'msq' ? ', choose all that apply' : ''})
          </span>
        </legend>
        <div className="flex flex-col gap-1">
          {(q.options ?? []).map((option, i) => (
            <label key={option} className="flex min-h-11 items-center gap-3 rounded-lg px-2 hover:bg-canvas">
              {q.kind === 'mcq' ? (
                <input type="radio" name={q.id} checked={value === i} onChange={() => onChange(i)} className="h-5 w-5 accent-primary" />
              ) : (
                <input
                  type="checkbox"
                  checked={picks.includes(i)}
                  onChange={(e) => onChange(e.target.checked ? [...picks, i].sort() : picks.filter((p) => p !== i))}
                  className="h-5 w-5 accent-primary"
                />
              )}
              <span className="text-ink">{option}</span>
            </label>
          ))}
        </div>
      </fieldset>
    );
  }
  return (
    <div className="glass rounded-xl2 p-4">
      <TextAreaField
        label={`${legend} (${q.marks} marks)`}
        rows={q.kind === 'code' ? 8 : 4}
        value={typeof value === 'string' ? value : ''}
        onChange={(e) => onChange(e.target.value)}
        onFocus={onFocus}
        onPaste={onPaste}
        spellCheck={q.kind !== 'code'}
        className={q.kind === 'code' ? 'font-mono text-sm' : ''}
        hint={q.kind === 'code' ? `Write ${q.language ?? 'code'} here. It is read by a person, not run.` : undefined}
      />
    </div>
  );
}

/** The candidate's assignment, from the emailed link: windowed, timed, autosaved, one attempt (Prompt 2). */
export function TakeAssignmentPage() {
  const { token = '' } = useParams();
  useDocumentTitle('Your assignment');
  useNoIndex();
  const path = `/assignment/${encodeURIComponent(token)}`;
  const [attemptKey, setAttemptKey] = useState(() => readKey(token));
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [left, setLeft] = useState<number | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState('');
  const [finished, setFinished] = useState<TakeAssignment | null>(null);
  const [saved, setSaved] = useState('');
  const dirty = useRef(false);
  const times = useRef<Record<string, number>>({});
  const pastes = useRef<Record<string, number>>({});
  const tabSwitches = useRef(0);
  const active = useRef<string | null>(null);
  const offset = useRef(0); // server clock minus this browser's clock

  const page = useQuery({
    queryKey: ['assignment', token, attemptKey],
    queryFn: () => api<TakeAssignment>(path, { headers: attemptKey ? { 'X-Attempt-Key': attemptKey } : {} }),
    retry: false,
    refetchOnWindowFocus: false,
  });
  const data = finished ?? page.data;

  useEffect(() => {
    if (!page.data) return;
    offset.current = new Date(page.data.server_now).getTime() - Date.now();
    if (page.data.answers) setAnswers(page.data.answers);
    if (page.data.time_spent) times.current = { ...page.data.time_spent };
  }, [page.data]);

  const payload = useCallback(
    () => ({ answers, time_spent: times.current, pastes: pastes.current, tab_switches: tabSwitches.current }),
    [answers],
  );

  const save = useCallback(async () => {
    if (!attemptKey || !dirty.current) return;
    dirty.current = false;
    try {
      const result = await api<TakeAssignment>(`${path}/answers`, {
        method: 'POST',
        body: payload(),
        headers: { 'X-Attempt-Key': attemptKey },
      });
      if (result.state !== 'in_progress') setFinished(result);
      setSaved('Saved');
    } catch {
      dirty.current = true;
      setSaved('Not saved yet: we will try again');
    }
  }, [attemptKey, path, payload]);

  const submit = useCallback(async () => {
    try {
      const result = await api<TakeAssignment>(`${path}/submit`, {
        method: 'POST',
        body: payload(),
        headers: { 'X-Attempt-Key': attemptKey },
      });
      setFinished(result);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'We could not submit. Check your connection; your answers are saved.');
    }
  }, [attemptKey, path, payload]);

  // The timer, the time per question and the autosave.
  useEffect(() => {
    if (data?.state !== 'in_progress' || !data.deadline_at || finished) return;
    const deadline = new Date(data.deadline_at).getTime();
    const tick = window.setInterval(() => {
      const now = Date.now() + offset.current;
      const remaining = Math.max(0, Math.round((deadline - now) / 1000));
      setLeft(remaining);
      if (active.current && !document.hidden) {
        times.current[active.current] = (times.current[active.current] ?? 0) + 1;
        dirty.current = true;
      }
      if (remaining === 0) {
        window.clearInterval(tick);
        void submit(); // time is up: submitted automatically
      }
    }, 1000);
    const autosave = window.setInterval(() => void save(), SAVE_EVERY_MS);
    return () => {
      window.clearInterval(tick);
      window.clearInterval(autosave);
    };
  }, [data?.state, data?.deadline_at, finished, save, submit]);

  // Tab switches are counted as a signal (never proof of anything); nothing else about the device is read.
  useEffect(() => {
    const onVisibility = () => {
      if (document.hidden && data?.state === 'in_progress') {
        tabSwitches.current += 1;
        dirty.current = true;
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [data?.state]);

  const start = async () => {
    setError('');
    try {
      const result = await api<TakeAssignment & { key: string }>(`${path}/start`, { method: 'POST', body: { confirm: true } });
      try {
        sessionStorage.setItem(keyFor(token), result.key);
      } catch {
        /* private mode: the key lives in memory for this tab */
      }
      setAttemptKey(result.key);
      setAsking(false);
    } catch (e) {
      setAsking(false);
      setError(e instanceof ApiError ? e.message : 'We could not start the assignment.');
    }
  };

  const setAnswer = (id: string, value: Answer) => {
    setAnswers((prev) => ({ ...prev, [id]: value }));
    active.current = id;
    dirty.current = true;
    setSaved('');
  };

  if (page.isPending && !finished) return <PageLoader label="Loading your assignment" />;
  if (page.isError && !finished) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-10">
        <h1 className="mb-4 font-display text-2xl font-semibold text-ink">Your assignment</h1>
        <ErrorNote>This assignment link is not valid. Use the link from your email, or sign in to see your applications.</ErrorNote>
      </div>
    );
  }
  const d = data as TakeAssignment;
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <header className="mb-6">
        <h1 className="font-display text-2xl font-semibold text-ink sm:text-3xl">{d.template_name}</h1>
        <p className="text-sm text-muted">
          {d.job.title}
          {d.job.company ? ` · ${d.job.company}` : ''} · {d.question_count} questions · {d.total_marks} marks · {d.duration_minutes} minutes
        </p>
      </header>
      {error && <ErrorNote>{error}</ErrorNote>}
      {d.state === 'before' && (
        <section className="glass rounded-xl2 p-5">
          <p className="text-ink">Your assignment opens {d.window_label}.</p>
          <p className="mt-2 text-sm text-muted">Come back to this link inside the window. The timer starts only when you press Start.</p>
        </section>
      )}
      {d.state === 'open' && !d.started_elsewhere && (
        <section className="glass rounded-xl2 p-5">
          <p className="text-ink">The window is open: {d.window_label}.</p>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink-soft">
            <li>You get {d.duration_minutes} minutes once you start, and one attempt only.</li>
            <li>Answers save as you go and are submitted automatically when the time is up.</li>
            <li>
              The page notes how long you spend on each question, tab switches and pastes. These are signals for the recruiter, not proof of
              anything.
            </li>
          </ul>
          {d.instructions && <p className="mt-3 text-sm text-ink-soft">{d.instructions}</p>}
          <Button className="mt-4" onClick={() => setAsking(true)}>
            Start the assignment
          </Button>
        </section>
      )}
      {d.state === 'in_progress' && d.started_elsewhere && (
        <ErrorNote>This assignment was started in another browser or tab. One attempt only: go back to that one.</ErrorNote>
      )}
      {d.state === 'in_progress' && !d.started_elsewhere && d.questions && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setAsking(true);
          }}
          className="flex flex-col gap-4"
        >
          <div className="glass sticky top-2 z-10 flex flex-wrap items-center justify-between gap-2 rounded-xl2 px-4 py-3">
            <p className="font-semibold text-ink" role="timer" aria-live="off">
              Time left: {left === null ? '…' : formatLeft(left)}
            </p>
            <p className="text-sm text-muted" role="status" aria-live="polite">
              {saved}
            </p>
          </div>
          {d.questions.map((q, i) => (
            <QuestionField
              key={q.id}
              q={q}
              index={i}
              value={answers[q.id] ?? null}
              onChange={(v) => setAnswer(q.id, v)}
              onFocus={() => {
                active.current = q.id;
              }}
              onPaste={() => {
                pastes.current[q.id] = (pastes.current[q.id] ?? 0) + 1;
                dirty.current = true;
              }}
            />
          ))}
          <Button type="submit" className="self-start">
            Submit the assignment
          </Button>
        </form>
      )}
      {d.state === 'submitted' && (
        <SuccessNote>
          {d.auto_submitted ? 'The time ran out and your answers were submitted automatically.' : 'Your assignment is submitted.'} Thank
          you: the recruiter reviews it next. You can close this page.
        </SuccessNote>
      )}
      {(d.state === 'missed' || d.state === 'closed') && (
        <ErrorNote>
          This assignment is closed.{' '}
          <Link to="/login" className="font-semibold underline">
            Sign in
          </Link>{' '}
          to see your applications.
        </ErrorNote>
      )}
      {asking && d.state === 'open' && (
        <ConfirmDialog
          title="Start the assignment now?"
          okLabel="OK, start"
          onCancel={() => setAsking(false)}
          onConfirm={() => void start()}
        >
          The {d.duration_minutes}-minute timer starts as soon as you press OK. One attempt only.
        </ConfirmDialog>
      )}
      {asking && d.state === 'in_progress' && (
        <ConfirmDialog
          title="Submit your answers?"
          okLabel="OK, submit"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            void submit();
          }}
        >
          You cannot change them after submitting.
        </ConfirmDialog>
      )}
    </div>
  );
}
