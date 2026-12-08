import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { AiProposal, BiasFlag, CandidateSummary, InterviewKit, MessageDraft, ResumeFeedback } from '@/lib/ai';
import { api } from '@/lib/api';
import { errorText } from '@/lib/pipeline';
import { AiLabel, ProposalCard } from './HiraAi';
import { CompareSlider } from './RoleSections';
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from './ui';

/** Copy a draft to the clipboard. Drafts are never applied anywhere by HIRA itself. */
export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="ghost"
      className="min-h-9 px-2 text-xs"
      onClick={() => {
        try {
          void navigator.clipboard?.writeText(text);
          setDone(true);
        } catch {
          setDone(false);
        }
      }}
    >
      {done ? 'Copied' : label}
    </Button>
  );
}

/** Prompt 9: wording check shown inline while a job is written, before it is published. */
export function BiasCheck({ fields }: { fields: Record<string, string> }) {
  const [flags, setFlags] = useState<BiasFlag[] | null>(null);
  const [failed, setFailed] = useState(false);
  const key = JSON.stringify(fields);
  useEffect(() => {
    if (!Object.values(fields).some((v) => v.trim())) {
      setFlags([]);
      return;
    }
    const timer = window.setTimeout(() => {
      api<{ flags: BiasFlag[] }>('/ai/copilot/bias-check', { method: 'POST', body: { fields } })
        .then((data) => {
          setFlags(data.flags);
          setFailed(false);
        })
        .catch(() => setFailed(true));
    }, 500);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return (
    <section aria-label="Wording check" className="rounded-xl border border-ink/15 p-4 md:col-span-2">
      <h2 className="text-sm font-semibold text-ink">Wording check</h2>
      <p className="text-xs text-muted">
        Flags gendered, age-related or exclusionary wording with a neutral alternative. Check it before you publish.
      </p>
      {failed && <p className="mt-2 text-sm text-muted">The wording check is not available right now.</p>}
      {flags && flags.length === 0 && !failed && <p className="mt-2 text-sm text-success">No biased wording found.</p>}
      {flags && flags.length > 0 && (
        <ul className="mt-2 space-y-1.5 text-sm">
          {flags.map((f) => (
            <li key={`${f.field}-${f.start}`}>
              <span className="font-semibold text-ink">“{f.term}”</span>{' '}
              <span className="text-muted">
                ({f.category_label.toLowerCase()}
                {f.field ? `, ${f.field.replace(/_/g, ' ')}` : ''})
              </span>
              : try “{f.suggestion}”. <span className="text-xs text-muted">{f.why}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Strengths, gaps and evidence from parsed skills and the score's explanation only (blind-safe). */
export function CandidateSummaryPanel({ appId }: { appId: string }) {
  const [asked, setAsked] = useState(false);
  const summary = useQuery({
    queryKey: ['ai-summary', appId],
    queryFn: () => api<CandidateSummary>(`/ai/copilot/applications/${appId}/summary`),
    enabled: asked,
  });
  if (!asked)
    return (
      <Button variant="secondary" onClick={() => setAsked(true)}>
        Summarise with HIRA
      </Button>
    );
  if (summary.isPending) return <p className="text-sm text-muted">Summarising…</p>;
  if (summary.isError) return <ErrorNote onRetry={() => void summary.refetch()}>Could not summarise this application.</ErrorNote>;
  const s = summary.data;
  return (
    <div className="text-sm">
      <p className="whitespace-pre-line text-ink">{s.summary}</p>
      {s.ai_generated && <AiLabel />}
      <p className="mt-2 text-xs text-muted">{s.note}</p>
    </div>
  );
}

const KINDS = [
  { value: 'shortlist', label: 'Shortlisted' },
  { value: 'assignment', label: 'Assignment' },
  { value: 'interview', label: 'Interview' },
  { value: 'rejection', label: 'Rejection (kind)' },
];

/** Draft an email from a template; the recruiter edits it, then confirms a card to send it. */
export function MessageDraftPanel({ appId }: { appId: string }) {
  const [kind, setKind] = useState('shortlist');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [aiMade, setAiMade] = useState(false);
  const [card, setCard] = useState<AiProposal | null>(null);
  const draft = useMutation({
    mutationFn: () => api<MessageDraft>(`/ai/copilot/applications/${appId}/message-draft`, { method: 'POST', body: { kind } }),
    onSuccess: (d) => {
      setSubject(d.subject);
      setBody(d.body);
      setAiMade(d.ai_generated);
      setCard(null);
    },
  });
  const prepare = useMutation({
    mutationFn: () => api<AiProposal>(`/ai/copilot/applications/${appId}/message`, { method: 'POST', body: { subject, body, kind } }),
    onSuccess: setCard,
  });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-48">
          <SelectField label="Email" value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </SelectField>
        </div>
        <Button variant="secondary" onClick={() => draft.mutate()} disabled={draft.isPending}>
          Draft with HIRA
        </Button>
      </div>
      {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
      {(subject || body) && (
        <>
          <TextField label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
          <TextAreaField
            label="Message"
            rows={7}
            value={body}
            hint="[first name] is filled in when it is sent. Never mention scores or personal details."
            onChange={(e) => setBody(e.target.value)}
          />
          {aiMade && <AiLabel />}
          {prepare.isError && <ErrorNote>{errorText(prepare.error)}</ErrorNote>}
          {!card && (
            <Button className="self-start" onClick={() => prepare.mutate()} disabled={prepare.isPending || !subject || !body}>
              Review and send
            </Button>
          )}
          {card && <ProposalCard proposal={card} />}
        </>
      )}
    </div>
  );
}

/** Questions and a rubric for one round: HIRA drafts, a card saves it, people edit it. */
export function InterviewKitPanel({ roundId, canEdit }: { roundId: string; canEdit: boolean }) {
  const client = useQueryClient();
  const kit = useQuery({ queryKey: ['ai-kit', roundId], queryFn: () => api<InterviewKit>(`/ai/copilot/rounds/${roundId}/kit`) });
  const [card, setCard] = useState<AiProposal | null>(null);
  const [preview, setPreview] = useState<InterviewKit['questions'] | null>(null);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState('');
  const draft = useMutation({
    mutationFn: () =>
      api<{ kit: { questions: InterviewKit['questions'] }; proposal: AiProposal }>(`/ai/copilot/rounds/${roundId}/kit-draft`, {
        method: 'POST',
      }),
    onSuccess: (d) => {
      setPreview(d.kit.questions);
      setCard(d.proposal);
    },
  });
  const save = useMutation({
    mutationFn: () =>
      api<InterviewKit>(`/ai/copilot/rounds/${roundId}/kit`, {
        method: 'PUT',
        body: {
          questions: text
            .split('\n')
            .map((q) => q.trim())
            .filter(Boolean)
            .map((q) => ({ text: q })),
          rubric: kit.data?.rubric ?? [],
        },
      }),
    onSuccess: (d) => {
      client.setQueryData(['ai-kit', roundId], d);
      setEditing(false);
    },
  });
  if (kit.isPending) return <p className="text-sm text-muted">Loading the kit…</p>;
  if (kit.isError) return <ErrorNote onRetry={() => void kit.refetch()}>Could not load the interview kit.</ErrorNote>;
  const data = kit.data;
  return (
    <div className="flex flex-col gap-2 text-sm">
      {data.exists ? (
        <>
          <ol className="list-decimal space-y-1 pl-5 text-ink">
            {data.questions.map((q) => (
              <li key={q.text}>{q.text}</li>
            ))}
          </ol>
          {data.rubric.length > 0 && (
            <p className="text-xs text-muted">Rubric: {data.rubric.map((r) => r.criterion).join(' · ')} (1 to 5)</p>
          )}
          <p className="text-xs text-muted">{data.source === 'hira' ? 'Drafted by HIRA, saved by your team.' : 'Edited by your team.'}</p>
        </>
      ) : (
        <p className="text-muted">No kit yet.</p>
      )}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => draft.mutate()} disabled={draft.isPending}>
            Draft a kit with HIRA
          </Button>
          {data.exists && !editing && (
            <Button
              variant="ghost"
              onClick={() => {
                setText(data.questions.map((q) => q.text).join('\n'));
                setEditing(true);
              }}
            >
              Edit questions
            </Button>
          )}
        </div>
      )}
      {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
      {preview && card && (
        <div>
          <p className="font-semibold text-ink">Draft questions</p>
          <ol className="list-decimal space-y-1 pl-5 text-ink-soft">
            {preview.map((q) => (
              <li key={q.text}>{q.text}</li>
            ))}
          </ol>
          <ProposalCard
            proposal={card}
            onDone={() => {
              void client.invalidateQueries({ queryKey: ['ai-kit', roundId] });
              setPreview(null);
            }}
          />
        </div>
      )}
      {editing && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
          className="flex flex-col gap-2"
        >
          <TextAreaField label="Questions (one per line)" rows={6} value={text} onChange={(e) => setText(e.target.value)} />
          {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
          <div className="flex gap-2">
            <Button type="submit" disabled={save.isPending}>
              Save kit
            </Button>
            <Button variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}

/** Prompt 9: feedback on the candidate's own resume for one job. Drafts to copy; nothing is edited. */
export function ResumeFeedbackPanel({ jobId }: { jobId: string }) {
  const ask = useMutation({
    mutationFn: () => api<ResumeFeedback>('/ai/coach/resume-feedback', { method: 'POST', body: { job_id: jobId } }),
  });
  const data = ask.data;
  return (
    <section className="glass rounded-xl2 p-5" aria-labelledby="resume-feedback-heading">
      <h2 id="resume-feedback-heading" className="font-display text-lg font-semibold text-ink">
        Resume feedback for this job
      </h2>
      <p className="text-sm text-muted">Matched and missing skills, weaker bullet points with a suggested rewrite, and formatting tips.</p>
      {!data && (
        <Button className="mt-3" variant="secondary" onClick={() => ask.mutate()} disabled={ask.isPending}>
          {ask.isPending ? 'Reading your resume…' : 'Get resume feedback'}
        </Button>
      )}
      {ask.isError && <ErrorNote>{errorText(ask.error)}</ErrorNote>}
      {data && (
        <div className="mt-3 flex flex-col gap-3 text-sm">
          {data.source !== 'none' && (
            <p className="text-ink">
              Matched: {data.matched.join(', ') || 'none of the required skills yet'}. Missing required:{' '}
              {data.missing_required.join(', ') || 'none'}.
            </p>
          )}
          {data.weak_bullets.length > 0 && (
            <CompareSlider before={data.weak_bullets.map((b) => b.line)} after={data.weak_bullets.map((b) => b.suggestion)} />
          )}
          {data.weak_bullets.length > 0 && (
            <div>
              <h3 className="font-semibold text-ink">Bullet points to strengthen</h3>
              <ul className="mt-1 space-y-3">
                {data.weak_bullets.map((b) => (
                  <li key={b.line}>
                    <p className="text-ink-soft">“{b.line}”</p>
                    <p className="text-xs text-muted">{b.issues.join(' ')}</p>
                    <p className="text-ink">
                      Try: {b.suggestion} <CopyButton text={b.suggestion} label="Copy rewrite" />
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div>
            <h3 className="font-semibold text-ink">Formatting tips</h3>
            <ul className="list-disc pl-5 text-ink-soft">
              {data.tips.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-muted">{data.note}</p>
        </div>
      )}
    </section>
  );
}
