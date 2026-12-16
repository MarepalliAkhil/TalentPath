import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Declarations, ReviewSummary } from '@/components/ApplicationReview';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { ReasonChips } from '@/components/fit';
import { AiConsentNotice } from '@/components/HiraAi';
import { HiraAvatar } from '@/components/HiraAvatar';
import { Icon } from '@/components/Icon';
import { PasswordStrength } from '@/components/PasswordStrength';
import { Button, ErrorNote, PageLoader, SuccessNote, TextField, buttonClass } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { applyChat, speechRecognition, SPEECH_LANG, type ChatChip, type ChatLine, type ChatPayload, type ChatState } from '@/lib/applyChat';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';
import type { FitChip, PublicJob, User } from '@/lib/types';

/**
 * Apply with HIRA (D-144): the same application as the form, as a conversation. A full-screen sheet on
 * phones, a card on larger screens. Submit is always the candidate's own button on the review card.
 */
const PHASES = ['Resume', 'Details', 'Screening questions', 'Review'] as const;

/** Where the conversation is, in four phases (Prompt 13): resume, details, screening questions, review. */
function phaseOf(state?: ChatState | null): number {
  if (!state) return 0;
  if (state.stage === 'submitted') return PHASES.length;
  if (state.stage === 'review' || state.stage === 'fit') return 3;
  if (state.stage === 'fields' && state.asking?.key.startsWith('answers.')) return 2;
  if (state.stage === 'resume') return 0;
  return 1;
}

function Phases({ state }: { state: ChatState }) {
  const current = phaseOf(state);
  return (
    <ol aria-label="Application progress" className="flex items-center gap-1.5 border-b border-ink/10 px-3 py-2 sm:px-4">
      {PHASES.map((phase, i) => {
        const done = i < current;
        const now = i === current;
        return (
          <li key={phase} className="flex min-w-0 flex-1 flex-col gap-1" aria-current={now ? 'step' : undefined}>
            <span
              aria-hidden="true"
              className={`h-1.5 rounded-full ${done ? 'bg-lime ring-1 ring-midnight/20' : now ? 'bg-ink/60' : 'bg-ink/10'}`}
            />
            <span className={`text-[11px] font-semibold leading-tight ${now ? 'text-ink' : 'text-muted'}`}>
              {phase}
              <span className="sr-only">{done ? ' (done)' : now ? ' (now)' : ''}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Shell({
  title,
  slug,
  progress,
  state,
  children,
}: {
  title: string;
  slug: string;
  progress?: { done: number; total: number };
  state?: ChatState;
  children: ReactNode;
}) {
  return (
    <section
      aria-label="Apply with HIRA"
      className="glass-strong fixed inset-0 z-50 flex flex-col sm:static sm:z-auto sm:mx-auto sm:min-h-[70dvh] sm:max-w-2xl sm:rounded-xl2 sm:shadow-lift"
    >
      <header className="flex items-center gap-3 border-b border-ink/10 p-3 sm:p-4">
        <HiraAvatar pose="avatar" size={44} float />
        <div className="mr-auto min-w-0">
          <h1 className="truncate font-display text-lg font-semibold text-ink">Apply with HIRA</h1>
          <p className="truncate text-xs text-muted">
            {title}
            {state?.mode === 'llm' && ' · AI generated, check before you act'}
          </p>
        </div>
        {progress && progress.total > 0 && (
          <p className="text-xs font-medium text-muted" aria-label={`${progress.done} of ${progress.total} answers done`}>
            {progress.done}/{progress.total}
          </p>
        )}
        <Link to={`/jobs/${slug}`} aria-label="Close and go back to the job" className="icon-btn">
          <Icon name="close" className="h-5 w-5" />
        </Link>
      </header>
      {state && <Phases state={state} />}
      {children}
    </section>
  );
}

function Bubble({ line }: { line: Pick<ChatLine, 'role' | 'text'> }) {
  const mine = line.role === 'you';
  return (
    <div className={mine ? 'ml-10 text-right' : 'mr-6 flex items-start gap-2'}>
      {!mine && <HiraAvatar pose="avatar" size={28} />}
      <p className="sr-only">{mine ? 'You said:' : 'HIRA said:'}</p>
      <p
        className={`inline-block whitespace-pre-line rounded-xl px-3 py-2 text-left text-sm shadow-card ${mine ? 'bg-midnight text-snow' : 'bg-white text-ink'}`}
      >
        {line.text}
      </p>
    </div>
  );
}

function Chips({ chips, onPick, disabled }: { chips: ChatChip[]; onPick: (chip: ChatChip) => void; disabled?: boolean }) {
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label="Quick answers">
      {chips.map((chip) => (
        <button
          key={chip.value}
          type="button"
          disabled={disabled}
          onClick={() => onPick(chip)}
          className="glass-pill min-h-9 rounded-full px-3 py-1 text-sm font-medium text-ink hover:border-lime hover:shadow-glow-lime disabled:opacity-50"
        >
          {chip.label}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- not signed in: email, code, account
function SignUp({ slug }: { slug: string }) {
  const client = useQueryClient();
  const started = useRef(Date.now());
  const [step, setStep] = useState<'email' | 'code' | 'account'>('email');
  const [email, setEmail] = useState('');
  const [website, setWebsite] = useState('');
  const [code, setCode] = useState('');
  const [ticket, setTicket] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [terms, setTerms] = useState(false);
  const [sent, setSent] = useState('');
  const start = useMutation({
    mutationFn: () =>
      api<{ detail: string }>('/apply-chat/start', { method: 'POST', body: { email, website, started_at: String(started.current) } }),
    onSuccess: (data) => {
      setSent(data.detail);
      setStep('code');
    },
  });
  const verify = useMutation({
    mutationFn: () => api<{ ticket: string }>('/apply-chat/verify', { method: 'POST', body: { email, code } }),
    onSuccess: (data) => {
      setTicket(data.ticket);
      setStep('account');
    },
  });
  const account = useMutation({
    mutationFn: () =>
      api<{ user: User }>('/apply-chat/account', { method: 'POST', body: { ticket, full_name: name, password, accept_terms: terms } }),
    onSuccess: (data) => client.setQueryData(['me'], data.user),
  });
  const fields = (m: { error: unknown }) => (m.error instanceof ApiError ? m.error.fieldErrors : {});
  const next = encodeURIComponent(`/jobs/${slug}/apply-chat`);
  return (
    <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-4">
      <Bubble line={{ role: 'hira', text: "Hi, I'm HIRA. To apply, I'll first make you a candidate account. What is your email?" }} />
      {step === 'email' && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            start.mutate();
          }}
        >
          <TextField
            label="Your email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            error={fields(start).email}
            required
          />
          {/* People never see or fill this field; automated senders do. */}
          <div className="absolute -left-[9999px]" aria-hidden="true">
            <label htmlFor="apply-website">Website</label>
            <input id="apply-website" tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
          </div>
          {start.isError && !fields(start).email && <ErrorNote>{errorText(start.error)}</ErrorNote>}
          <Button type="submit" className="self-start" disabled={start.isPending || !email}>
            {start.isPending ? 'Sending…' : 'Send me a code'}
          </Button>
          <p className="text-sm text-muted">
            Already have an account?{' '}
            <Link to={`/login?next=${next}`} className="font-semibold text-primary-strong underline">
              Sign in
            </Link>
          </p>
        </form>
      )}
      {step !== 'email' && <Bubble line={{ role: 'you', text: email }} />}
      {step === 'code' && (
        <>
          <Bubble line={{ role: 'hira', text: `${sent} If you already have an account, the email tells you to sign in instead.` }} />
          <form
            className="flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              verify.mutate();
            }}
          >
            <TextField
              label="6-digit code"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              error={fields(verify).code}
              required
            />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={verify.isPending || code.length !== 6}>
                {verify.isPending ? 'Checking…' : 'Check the code'}
              </Button>
              <Button variant="ghost" onClick={() => setStep('email')}>
                Use another email
              </Button>
            </div>
          </form>
        </>
      )}
      {step === 'account' && (
        <>
          <Bubble
            line={{
              role: 'hira',
              text: 'Email confirmed. Your name, and a password for your account. The password goes into this secure field only; it is never part of our chat.',
            }}
          />
          <form
            className="flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              account.mutate();
            }}
          >
            <TextField
              label="Full name"
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={fields(account).full_name}
              required
            />
            <TextField
              label="Password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              error={fields(account).password}
              aria-describedby="apply-password-strength"
              required
            />
            <PasswordStrength value={password} id="apply-password-strength" />
            <label className="flex items-start gap-2 text-sm text-ink">
              <input type="checkbox" className="mt-1 h-4 w-4" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
              <span>
                I accept the{' '}
                <Link to="/terms" target="_blank" className="font-semibold text-primary-strong underline">
                  Terms and Conditions
                </Link>{' '}
                and the{' '}
                <Link to="/privacy" target="_blank" className="font-semibold text-primary-strong underline">
                  Privacy Policy
                </Link>
                .
              </span>
            </label>
            {fields(account).accept_terms && <p className="text-sm font-medium text-danger">{fields(account).accept_terms}</p>}
            {account.isError && (fields(account).ticket || fields(account).email) && (
              <ErrorNote>{fields(account).ticket || fields(account).email}</ErrorNote>
            )}
            <Button type="submit" className="self-start" disabled={account.isPending}>
              {account.isPending ? 'Creating…' : 'Create my account'}
            </Button>
          </form>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- the conversation
function RolesInput({ onSend, disabled }: { onSend: (text: string) => void; disabled: boolean }) {
  const [row, setRow] = useState({ title: '', company: '', start: '', end: '' });
  const ok = row.title.trim() && row.company.trim() && /^\d{4}-\d{2}$/.test(row.start) && (row.end === '' || /^\d{4}-\d{2}$/.test(row.end));
  return (
    <form
      aria-label="Your latest role"
      className="grid gap-2 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (ok) onSend(`${row.title.trim()} at ${row.company.trim()}, ${row.start} to ${row.end || 'present'}`);
      }}
    >
      <TextField label="Job title" value={row.title} onChange={(e) => setRow({ ...row, title: e.target.value })} />
      <TextField label="Company" value={row.company} onChange={(e) => setRow({ ...row, company: e.target.value })} />
      <TextField label="Start month" type="month" value={row.start} onChange={(e) => setRow({ ...row, start: e.target.value })} />
      <TextField
        label="End month (empty if current)"
        type="month"
        value={row.end}
        onChange={(e) => setRow({ ...row, end: e.target.value })}
      />
      <Button type="submit" className="self-start" disabled={disabled || !ok}>
        Send role
      </Button>
    </form>
  );
}

function Composer({ state, busy, onSend }: { state: ChatState; busy: boolean; onSend: (payload: ChatPayload) => void }) {
  const [text, setText] = useState('');
  const [listening, setListening] = useState(false);
  const recognition = useRef<{ stop: () => void } | null>(null);
  const Speech = speechRecognition();
  const input = state.asking?.input ?? 'text';
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return;
    onSend({ text: text.trim() });
    setText('');
  };
  const mic = () => {
    if (!Speech) return;
    if (listening) {
      recognition.current?.stop();
      return;
    }
    const r = new Speech();
    r.lang = SPEECH_LANG[state.language] ?? 'en-IN';
    r.interimResults = false;
    // What was heard goes into the box, where the candidate can correct it before sending.
    r.onresult = (event) => setText((t) => `${t} ${event.results[0]?.[0]?.transcript ?? ''}`.trim());
    r.onend = () => setListening(false);
    r.onerror = () => setListening(false);
    recognition.current = r;
    setListening(true);
    r.start();
  };
  return (
    <form onSubmit={submit} className="flex items-end gap-2">
      <label htmlFor="apply-chat-input" className="sr-only">
        Your answer
      </label>
      {input === 'date' && (
        <input
          type="date"
          aria-label="Pick a date"
          onChange={(e) => setText(e.target.value)}
          className="min-h-11 rounded-xl border border-ink/15 bg-white px-2 text-sm"
        />
      )}
      <input
        id="apply-chat-input"
        type="text"
        value={text}
        maxLength={1000}
        onChange={(e) => setText(e.target.value)}
        placeholder={state.stage === 'review' ? 'For example: change my expected CTC' : 'Type your answer'}
        className="min-h-11 min-w-0 flex-1 rounded-xl border border-ink/15 bg-white px-3 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30"
      />
      {Speech && (
        <button
          type="button"
          onClick={mic}
          aria-pressed={listening}
          aria-label={listening ? 'Stop listening' : 'Speak your answer'}
          className={`flex h-11 w-11 items-center justify-center rounded-xl border ${listening ? 'border-danger bg-danger/10 text-danger' : 'border-ink/15 bg-white text-ink-soft'}`}
        >
          <Icon name="mic" className="h-5 w-5" />
        </button>
      )}
      <button
        type="submit"
        aria-label="Send"
        disabled={busy || !text.trim()}
        className="flex h-11 w-11 items-center justify-center rounded-xl bg-lime text-midnight shadow-card hover:shadow-glow-lime disabled:opacity-50"
      >
        <Icon name="send" className="h-5 w-5" />
      </button>
    </form>
  );
}

function ReviewCard({
  state,
  slug,
  onEdit,
  onSubmitted,
}: {
  state: ChatState;
  slug: string;
  onEdit: (key: string) => void;
  onSubmitted: (s: ChatState) => void;
}) {
  const [boxes, setBoxes] = useState({ info_true: false, accept_terms: false });
  const [errors, setErrors] = useState<{ info_true?: string; accept_terms?: string }>({});
  const submit = useMutation({ mutationFn: () => applyChat.submit(slug, boxes), onSuccess: onSubmitted });
  if (!state.review) return null;
  const rows = state.review.sections.flatMap((section) =>
    section.items.map((item) => ({
      label: item.label,
      value: item.value,
      onEdit: item.key === 'use_profile_resume' ? undefined : () => onEdit(item.key),
    })),
  );
  const press = () => {
    const missing = {
      info_true: boxes.info_true ? undefined : 'Confirm that the information is true.',
      accept_terms: boxes.accept_terms ? undefined : 'Accept the Terms and Conditions and the Privacy Policy.',
    };
    setErrors(missing);
    if (!missing.info_true && !missing.accept_terms) submit.mutate();
  };
  return (
    <section aria-label="Review your application" className="flex flex-col gap-3 rounded-xl bg-white p-3">
      <h2 className="font-display text-base font-semibold text-ink">Review and submit</h2>
      <ReviewSummary rows={rows} />
      <Declarations
        infoTrue={boxes.info_true}
        acceptTerms={boxes.accept_terms}
        termsVersion={state.review.terms_version}
        onChange={(patch) => setBoxes((b) => ({ ...b, ...patch }))}
        errors={errors}
      />
      {submit.isError && <ErrorNote>{errorText(submit.error)}</ErrorNote>}
      <Button onClick={press} disabled={submit.isPending} className="self-start">
        {submit.isPending ? 'Sending application…' : 'Submit application'}
      </Button>
    </section>
  );
}

function CandidateChat({ slug, title }: { slug: string; title: string }) {
  const client = useQueryClient();
  const [params] = useSearchParams();
  const later = params.get('later');
  const chat = useQuery({ queryKey: ['apply-chat', slug], queryFn: () => applyChat.open(slug, later), retry: false });
  const [lines, setLines] = useState<ChatLine[]>([]);
  const [state, setState] = useState<ChatState | null>(null);
  const [basic, setBasic] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (chat.data) {
      setState(chat.data);
      setLines(chat.data.messages);
    }
  }, [chat.data]);
  useEffect(() => {
    log.current?.scrollTo?.({ top: log.current.scrollHeight });
  }, [lines.length]);

  const apply = (next: ChatState) => {
    setState(next);
    setLines((old) => [...old, ...next.messages]);
  };
  const send = useMutation({ mutationFn: (payload: ChatPayload) => applyChat.send(slug, payload), onSuccess: apply });
  const upload = useMutation({ mutationFn: (file: File) => applyChat.resume(slug, file), onSuccess: apply });
  const saveLater = useMutation({ mutationFn: () => applyChat.later(slug) });
  const remove = useMutation({
    mutationFn: () => applyChat.deleteTranscript(slug),
    onSuccess: () => {
      setConfirmDelete(false);
      void client.invalidateQueries({ queryKey: ['apply-chat', slug] });
    },
  });

  if (chat.isPending) return <PageLoader label="Opening the chat" />;
  // Same frame (and page heading) as every other state of this page (D-174 follow-up).
  if (chat.error instanceof ApiError && chat.error.status === 409)
    return (
      <Shell title={title} slug={slug}>
        <div className="p-4">
          <SuccessNote>
            You have already applied for this job.{' '}
            <Link to="/candidate" className="font-semibold underline">
              See my applications
            </Link>
          </SuccessNote>
        </div>
      </Shell>
    );
  if (chat.isError || !state)
    return (
      <Shell title={title} slug={slug}>
        <div className="p-4">
          <ErrorNote onRetry={() => void chat.refetch()}>{chat.error ? errorText(chat.error) : 'We could not open the chat.'}</ErrorNote>
        </div>
      </Shell>
    );

  const busy = send.isPending || upload.isPending;
  const pick = (chip: ChatChip) => send.mutate({ chip: chip.value });
  const chips =
    state.proposed?.chips ??
    (state.stage === 'fields'
      ? (state.asking?.chips ?? [])
      : state.stage === 'fit'
        ? state.fit_chips
        : state.stage === 'resume'
          ? state.resume.chips
          : []);
  const showAi = state.ai.available && !state.ai.consented && !basic;

  return (
    <Shell title={title} slug={slug} progress={state.progress} state={state}>
      <div ref={log} role="log" aria-live="polite" aria-label="Conversation" className="flex flex-1 flex-col gap-3 overflow-y-auto p-4">
        {lines.map((line, i) => (
          <Bubble key={`${line.at}-${i}`} line={line} />
        ))}
        {state.stage === 'checklist' && state.checklist.length > 0 && (
          <section aria-label="What I found on your resume" className="rounded-xl bg-white p-3">
            <ul className="flex flex-col gap-2 text-sm">
              {state.checklist.map((item) => (
                <li key={item.key} className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <span className="text-muted">{item.label}:</span> <span className="font-medium text-ink">{item.value}</span>
                  </span>
                  <span className="flex gap-2">
                    <button
                      type="button"
                      className="text-xs font-semibold text-primary-strong underline"
                      onClick={() => send.mutate({ action: 'edit', key: item.key })}
                    >
                      Correct<span className="sr-only"> {item.label}</span>
                    </button>
                    <button
                      type="button"
                      className="text-xs font-semibold text-muted underline"
                      onClick={() => send.mutate({ action: 'drop', key: item.key })}
                    >
                      Remove<span className="sr-only"> {item.label}</span>
                    </button>
                  </span>
                </li>
              ))}
            </ul>
            <Button className="mt-3 min-h-9 px-3" disabled={busy} onClick={() => send.mutate({ action: 'confirm_all' })}>
              {state.checklist_chips[0]?.label ?? 'Confirm all'}
            </Button>
          </section>
        )}
        {state.fit && state.stage !== 'fit' && (
          <section aria-label="Fit preview" className="rounded-xl bg-white p-3 text-sm">
            <p className="font-semibold text-ink">
              {state.fit.band_label} · {state.fit.score}/100
            </p>
            <div className="mt-2">
              <ReasonChips chips={state.fit.chips as FitChip[]} limit={6} />
            </div>
            <p className="mt-2 text-xs text-muted">A preview only: it decides nothing, and a recruiter reviews every application.</p>
          </section>
        )}
        {state.stage === 'review' && (
          <ReviewCard state={state} slug={slug} onEdit={(key) => send.mutate({ action: 'edit', key })} onSubmitted={apply} />
        )}
        {state.stage === 'submitted' && state.submitted && (
          <section aria-label="Application sent" className="rounded-xl bg-white p-3 text-sm">
            <SuccessNote>Application sent. You can track it under My applications.</SuccessNote>
            <Link to="/candidate" className={buttonClass('secondary', 'mt-3')}>
              My applications
            </Link>
            {state.submitted.similar.length > 0 && (
              <>
                <h2 className="mt-4 font-semibold text-ink">Similar jobs</h2>
                <ul className="mt-2 flex flex-col gap-1.5">
                  {state.submitted.similar.map((j) => (
                    <li key={j.slug}>
                      <Link
                        to={`/jobs/${j.slug}`}
                        className="block rounded-lg border border-ink/10 px-3 py-2 hover:ring-2 hover:ring-primary/30"
                      >
                        <span className="font-semibold text-ink">{j.title}</span>
                        <span className="block text-xs text-muted">
                          {j.location} · {j.band_label}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        )}
        {busy && <p className="text-sm text-muted">HIRA is reading…</p>}
        {(send.isError || upload.isError) && <ErrorNote>{errorText(send.error ?? upload.error)}</ErrorNote>}
      </div>

      {state.stage !== 'submitted' && (
        <div className="flex flex-col gap-2 border-t border-ink/10 p-3">
          {showAi && (
            <AiConsentNotice
              consent={null}
              onAccepted={() => void client.invalidateQueries({ queryKey: ['apply-chat', slug] })}
              onBasic={() => setBasic(true)}
            />
          )}
          <Chips chips={chips} onPick={pick} disabled={busy} />
          {state.stage === 'resume' && (
            <div>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                className="sr-only"
                id="apply-chat-resume"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) upload.mutate(file);
                  e.target.value = '';
                }}
              />
              <label htmlFor="apply-chat-resume" className={buttonClass('secondary', 'cursor-pointer')}>
                Upload resume (PDF or DOCX, up to 5 MB)
              </label>
            </div>
          )}
          {state.stage === 'fields' && state.asking?.input === 'roles' && !state.proposed && (
            <RolesInput disabled={busy} onSend={(text) => send.mutate({ text })} />
          )}
          {state.stage !== 'resume' && <Composer state={state} busy={busy} onSend={(p) => send.mutate(p)} />}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            {state.stage === 'fields' && (
              <button
                type="button"
                className="font-semibold text-primary-strong underline"
                onClick={() => send.mutate({ action: 'back' })}
                disabled={busy}
              >
                Go back
              </button>
            )}
            <button
              type="button"
              className="font-semibold text-primary-strong underline"
              onClick={() => saveLater.mutate()}
              disabled={saveLater.isPending}
            >
              Save and continue later
            </button>
            <Link to={`/jobs/${slug}/apply`} className="font-semibold text-primary-strong underline">
              Switch to the form
            </Link>
            <button type="button" className="font-semibold text-muted underline" onClick={() => setConfirmDelete(true)}>
              Delete this conversation
            </button>
          </div>
          {saveLater.isSuccess && <p className="text-xs text-success">{saveLater.data.detail}</p>}
          <p className="text-xs text-muted">
            Only you can see this conversation; it is deleted after {state.retention_days} days. Recruiters see only your application.
            Drafts are kept for {state.draft_days} days.
          </p>
        </div>
      )}
      {confirmDelete && (
        <ConfirmDialog
          title="Delete this conversation?"
          okLabel="Delete"
          danger
          busy={remove.isPending}
          error={remove.isError ? errorText(remove.error) : undefined}
          onConfirm={() => remove.mutate()}
          onCancel={() => setConfirmDelete(false)}
        >
          The chat history goes. Your saved answers stay in your draft, so you can continue here or in the form.
        </ConfirmDialog>
      )}
    </Shell>
  );
}

export function ApplyChatPage() {
  const { slug = '' } = useParams();
  const { user, loading } = useAuth();
  const job = useQuery({
    queryKey: ['public-job', slug],
    queryFn: () => api<PublicJob>(`/public/jobs/${encodeURIComponent(slug)}`),
    retry: false,
  });
  useDocumentTitle(job.data ? `Apply with HIRA: ${job.data.title}` : 'Apply with HIRA');
  if (loading || job.isPending) return <PageLoader />;
  if (!job.data) return <ErrorNote onRetry={() => void job.refetch()}>We could not load this job.</ErrorNote>;
  const title = job.data.title;
  if (!user)
    return (
      <Shell title={title} slug={slug}>
        <SignUp slug={slug} />
      </Shell>
    );
  if (user.role !== 'candidate')
    return (
      <Shell title={title} slug={slug}>
        <p className="p-4 text-sm text-muted">You are signed in as {user.role_label}. Candidates apply from their own account.</p>
      </Shell>
    );
  return <CandidateChat slug={slug} title={title} />;
}
