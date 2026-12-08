import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { Button, Card, ErrorNote, PageHeader, PageLoader, SelectField, TextAreaField } from '@/components/ui';
import type { InterviewPrep, Practice, PracticeList } from '@/lib/ai';
import { api } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';

const ROUND_LABELS: Record<string, string> = {
  technical: 'Technical concepts',
  hr: 'HR',
  behavioural: 'Behavioural',
};

type Recognition = {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
};

/** The browser's speech recognition, where it exists (Chrome, Edge). Text input always works. */
function speechRecognition(): (new () => Recognition) | null {
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as (new () => Recognition) | null;
}

function VoiceButton({ onText }: { onText: (text: string) => void }) {
  const [listening, setListening] = useState(false);
  const ref = useRef<Recognition | null>(null);
  const Ctor = speechRecognition();
  if (!Ctor) return null;
  return (
    <Button
      variant="ghost"
      onClick={() => {
        if (listening) {
          ref.current?.stop();
          return;
        }
        const rec = new Ctor();
        rec.lang = 'en-IN';
        rec.interimResults = false;
        rec.onresult = (event) => {
          const parts = Array.from(event.results).map((r) => r[0]?.transcript ?? '');
          onText(parts.join(' '));
        };
        rec.onend = () => setListening(false);
        rec.onerror = () => setListening(false);
        ref.current = rec;
        setListening(true);
        rec.start();
      }}
      aria-pressed={listening}
    >
      {listening ? 'Stop listening' : 'Answer by voice'}
    </Button>
  );
}

function Prep() {
  const prep = useQuery({ queryKey: ['ai-prep'], queryFn: () => api<InterviewPrep>('/ai/coach/interview-prep') });
  if (prep.isPending) return null;
  if (prep.isError) return <ErrorNote onRetry={() => void prep.refetch()}>We could not load your interview preparation.</ErrorNote>;
  const data = prep.data;
  if (!data.rounds.length && !data.general.length) return null;
  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg font-semibold text-ink">Your upcoming rounds</h2>
      <p className="text-sm text-muted">How to prepare. HIRA never shares assignment questions, scorecards or anything internal.</p>
      <ul className="mt-3 space-y-4">
        {data.rounds.map((r) => (
          <li key={`${r.job}-${r.round}`}>
            <p className="font-semibold text-ink">
              {r.round} · {r.job}
            </p>
            <p className="text-sm text-muted">
              {r.duration_minutes} minutes · {r.mode} · {r.when}
            </p>
            {r.what_to_expect && <p className="mt-1 text-sm text-ink-soft">{r.what_to_expect}</p>}
            <ul className="mt-1 list-disc pl-5 text-sm text-ink-soft">
              {r.how_to_prepare.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </li>
        ))}
        {data.general.map((g) => (
          <li key={g} className="text-sm text-ink-soft">
            {g}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Session({ initial, onRestart }: { initial: Practice; onRestart: () => void }) {
  const [state, setState] = useState(initial);
  const [answer, setAnswer] = useState('');
  const heading = useRef<HTMLHeadingElement>(null);
  const send = useMutation({
    mutationFn: () => api<Practice>(`/ai/coach/practice/${state.id}/answer`, { method: 'POST', body: { answer } }),
    onSuccess: (next) => {
      setState(next);
      setAnswer('');
    },
  });
  useEffect(() => heading.current?.focus(), [state.answered]);
  const last = state.feedback[state.feedback.length - 1];
  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-xl bg-primary-soft px-3 py-2 text-sm text-primary-strong">{state.practice_only}</p>
      {last && (
        <Card>
          <h2 className="font-display text-lg font-semibold text-ink">Feedback on your answer</h2>
          <p className="text-sm text-muted">{last.question}</p>
          <p className="mt-2 text-sm font-semibold text-ink">Practice score: {last.score} of 5</p>
          {last.note && <p className="text-sm text-ink-soft">{last.note}</p>}
          <div className="mt-2 grid gap-3 sm:grid-cols-3">
            <div>
              <h3 className="text-sm font-semibold text-ink">Strengths</h3>
              <ul className="list-disc pl-5 text-sm text-ink-soft">
                {last.strengths.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-ink">To improve</h3>
              <ul className="list-disc pl-5 text-sm text-ink-soft">
                {last.gaps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-ink">A good answer covers</h3>
              <ul className="list-disc pl-5 text-sm text-ink-soft">
                {last.model_outline.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ul>
            </div>
          </div>
        </Card>
      )}
      {state.question ? (
        <Card>
          <h2 ref={heading} tabIndex={-1} className="font-display text-lg font-semibold text-ink">
            Question {state.question.index} of {state.total}
          </h2>
          <p className="mt-1 text-ink">{state.question.text}</p>
          <form
            className="mt-3 flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              send.mutate();
            }}
          >
            <TextAreaField label="Your answer" rows={6} value={answer} onChange={(e) => setAnswer(e.target.value)} />
            {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={send.isPending || !answer.trim()}>
                Submit answer
              </Button>
              <VoiceButton onText={(t) => setAnswer((a) => (a ? `${a} ${t}` : t))} />
            </div>
          </form>
        </Card>
      ) : (
        state.summary && (
          <Card>
            <h2 ref={heading} tabIndex={-1} className="font-display text-lg font-semibold text-ink">
              Practice summary
            </h2>
            <p className="mt-1 text-sm text-ink">
              Average practice score: {state.summary.practice_average} of {state.summary.out_of}
            </p>
            {state.summary.best_question && <p className="text-sm text-ink-soft">Your strongest answer: {state.summary.best_question}</p>}
            {state.summary.work_on.length > 0 && (
              <>
                <h3 className="mt-2 text-sm font-semibold text-ink">Work on</h3>
                <ul className="list-disc pl-5 text-sm text-ink-soft">
                  {state.summary.work_on.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </>
            )}
            <ul className="mt-2 list-disc pl-5 text-sm text-ink-soft">
              {state.summary.next_steps.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
            <Button className="mt-3" variant="secondary" onClick={onRestart}>
              Practise again
            </Button>
          </Card>
        )
      )}
    </div>
  );
}

/** Prompt 9: practice interviews for candidates. Private: recruiters never see answers or scores. */
export function PracticePage() {
  useDocumentTitle('Practice interview');
  const [params] = useSearchParams();
  const list = useQuery({ queryKey: ['ai-practice'], queryFn: () => api<PracticeList>('/ai/coach/practice') });
  const [job, setJob] = useState(params.get('job') ?? '');
  const [round, setRound] = useState(params.get('round') ?? 'technical');
  const [session, setSession] = useState<Practice | null>(null);
  const start = useMutation({
    mutationFn: () => api<Practice>('/ai/coach/practice', { method: 'POST', body: { job_id: job, round_type: round } }),
    onSuccess: setSession,
  });
  return (
    <>
      <PageHeader
        title="Practice interview"
        intro="Pick a job and a round. HIRA asks 5 to 8 questions from the job's skills, one at a time, and gives feedback on each answer."
      />
      <Prep />
      {session ? (
        <Session initial={session} onRestart={() => setSession(null)} />
      ) : (
        <Card>
          {list.isPending && <PageLoader />}
          {list.isError && <ErrorNote onRetry={() => void list.refetch()}>We could not load the jobs to practise for.</ErrorNote>}
          {list.data && (
            <form
              className="flex flex-col gap-3 sm:max-w-md"
              onSubmit={(e) => {
                e.preventDefault();
                start.mutate();
              }}
            >
              <SelectField label="Job" value={job} onChange={(e) => setJob(e.target.value)}>
                <option value="">Choose a job…</option>
                {list.data.jobs.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.title}
                    {j.applied ? ' (applied)' : ''}
                  </option>
                ))}
              </SelectField>
              <SelectField label="Round" value={round} onChange={(e) => setRound(e.target.value)}>
                {(list.data.round_types.length ? list.data.round_types : Object.keys(ROUND_LABELS)).map((r) => (
                  <option key={r} value={r}>
                    {ROUND_LABELS[r] ?? r}
                  </option>
                ))}
              </SelectField>
              {start.isError && <ErrorNote>{errorText(start.error)}</ErrorNote>}
              <Button type="submit" className="self-start" disabled={!job || start.isPending}>
                Start practice
              </Button>
              <p className="text-xs text-muted">
                Practice only. Your answers and scores stay with you and never affect an application. Want job matches instead? See your{' '}
                <Link to="/career" className="font-semibold text-primary-strong underline">
                  Career map
                </Link>
                .
              </p>
            </form>
          )}
        </Card>
      )}
    </>
  );
}
