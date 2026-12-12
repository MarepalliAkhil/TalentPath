import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { istInputToIso, istRange } from '@/lib/interviews';
import { errorText } from '@/lib/pipeline';
import type { ApplicationInterviews, Interviewer, StaffOffer } from '@/lib/types';
import { Dialog } from './Dialog';
import { OfferBadge } from './OfferBadge';
import { OfferForm } from './OfferForm';
import { draftBody, draftFrom, type OfferDraft } from '@/lib/offers';
import { SummaryView } from './scorecards';
import { Button, ErrorNote, SelectField, SuccessNote, TextField } from './ui';

const ROLE_WORD: Record<string, string> = { hr: 'HR', manager: 'Manager', employee: 'Employee', recruiter: 'Recruiter' };
const OUTCOME: Record<string, string> = { passed: 'Passed', not_passed: 'Not recommended' };

function ManualDialog({ data, appId, onClose }: { data: ApplicationInterviews; appId: string; onClose: () => void }) {
  const client = useQueryClient();
  const people = useQuery({ queryKey: ['interviewers'], queryFn: () => api<{ results: Interviewer[] }>('/interviewers') });
  // Only the rounds of the stage the candidate is in (technical interview or HR round).
  const rounds = data.rounds.filter((r) => !data.stage || !r.round.stage || r.round.stage === data.stage);
  const first = rounds.find((r) => r.outcome !== 'passed') ?? rounds[0];
  const [round, setRound] = useState(first?.round.id ?? '');
  const [when, setWhen] = useState('');
  const [link, setLink] = useState('');
  const [chosen, setChosen] = useState<string[]>([]);
  const save = useMutation({
    mutationFn: () =>
      api(`/applications/${appId}/interviews/manual`, {
        method: 'POST',
        body: { round_id: round, starts_at: istInputToIso(when), interviewer_ids: chosen, meeting_link: link || undefined },
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['application-interviews', appId] });
      onClose();
    },
  });
  const current = data.rounds.find((r) => r.round.id === round)?.round;
  const pool = current?.pool ?? [];
  const poolIds = new Set(pool.map((p) => p.id));
  // HR round: HR people first; technical rounds: managers first. Then pool members, then by name.
  const lead = current?.stage === 'hr' ? 'hr' : 'manager';
  const rank = (p: Interviewer) => ((p.role ?? '') === lead ? 0 : 2) - (poolIds.has(p.id) ? 1 : 0);
  const options = [...(people.data?.results ?? [])].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
  return (
    <Dialog title="Schedule by hand" description="Same clash checks as HIRA: nobody can be double booked." onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
        className="flex flex-col gap-3"
      >
        <SelectField label="Round" value={round} onChange={(e) => setRound(e.target.value)}>
          {rounds.map((r) => (
            <option key={r.round.id} value={r.round.id}>
              {r.round.name} ({r.round.duration_minutes} min)
            </option>
          ))}
        </SelectField>
        <TextField label="Start (IST)" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required />
        <TextField
          label="Meeting link (optional)"
          type="url"
          value={link}
          onChange={(e) => setLink(e.target.value)}
          hint="Paste a Google Meet, Teams or Zoom link. Without one, the email carries a clearly marked placeholder."
        />
        <fieldset>
          <legend className="mb-1 text-sm font-medium text-ink">
            Interviewers ({lead === 'hr' ? 'HR people' : 'managers'} first, then pool members)
          </legend>
          <div className="grid max-h-48 gap-1 overflow-y-auto rounded-xl bg-canvas p-2" role="group" aria-label="Interviewers" tabIndex={0}>
            {options.map((p) => (
              <label key={p.id} className="flex min-h-11 items-center gap-2 rounded-lg px-2 text-sm hover:bg-canvas">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-primary"
                  checked={chosen.includes(p.id)}
                  onChange={(e) => setChosen(e.target.checked ? [...chosen, p.id] : chosen.filter((x) => x !== p.id))}
                />
                {p.name}
                <span className="text-xs text-muted">{ROLE_WORD[p.role ?? ''] ?? p.role}</span>
                {poolIds.has(p.id) && <span className="text-xs text-muted">· in pool</span>}
                <span className="ml-auto text-xs text-muted">{p.interviews_this_week} this week</span>
              </label>
            ))}
          </div>
        </fieldset>
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <Button type="submit" className="self-start" disabled={!when || !chosen.length || save.isPending}>
          Book it
        </Button>
      </form>
    </Dialog>
  );
}

function DraftOffer({ appId, designation, onClose }: { appId: string; designation: string; onClose: () => void }) {
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: (draft: OfferDraft) => api<StaffOffer>(`/applications/${appId}/offers`, { method: 'POST', body: draftBody(draft) }),
    onSuccess: (offer) => navigate(`/offers/${offer.id}`),
  });
  return (
    <Dialog title="Draft an offer" description="It goes to the hiring manager, then HR, before you can send it." onClose={onClose}>
      <OfferForm
        initial={draftFrom(undefined, undefined, designation)}
        submitLabel="Save draft"
        busy={create.isPending}
        error={create.error}
        onSubmit={(d) => create.mutate(d)}
        onCancel={onClose}
      />
    </Dialog>
  );
}

/** Rounds, interviews and scorecard summaries for one application (inside the application drawer). */
function MeetingLink({ interviewId, appId }: { interviewId: string; appId: string }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [link, setLink] = useState('');
  const save = useMutation({
    mutationFn: () => api(`/interviews/${interviewId}/link`, { method: 'POST', body: { meeting_link: link } }),
    onSuccess: () => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: ['application-interviews', appId] });
    },
  });
  if (!open) {
    return (
      <Button variant="ghost" className="min-h-9 px-2 text-xs" onClick={() => setOpen(true)}>
        Add the real meeting link
      </Button>
    );
  }
  return (
    <form
      className="mt-2 flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextField label="Google Meet, Teams or Zoom link" type="url" value={link} onChange={(e) => setLink(e.target.value)} required />
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          Save and email everyone
        </Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function InterviewPanel({
  appId,
  jobTitle,
  canOffer: offerAllowed = false,
}: {
  appId: string;
  jobTitle: string;
  /** HR only, after a passed HR round (decided by the HR page). */
  canOffer?: boolean;
}) {
  const { user } = useAuth();
  const client = useQueryClient();
  const [manual, setManual] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const data = useQuery({
    queryKey: ['application-interviews', appId],
    queryFn: () => api<ApplicationInterviews>(`/applications/${appId}/interviews`),
  });
  const propose = useMutation({
    mutationFn: () => api(`/applications/${appId}/interviews/propose`, { method: 'POST' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['application-interviews', appId] }),
  });
  if (data.isPending) return <p className="text-sm text-muted">Loading interviews…</p>;
  if (data.isError || !data.data) return <ErrorNote>Could not load interviews.</ErrorNote>;
  const d = data.data;
  const canOffer =
    offerAllowed &&
    user?.role === 'hr' &&
    ['hr_round', 'offer'].includes(d.status) &&
    (!d.offer || ['revoked', 'declined', 'expired'].includes(d.offer.status));

  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted">
        {d.hira_enabled ? 'HIRA schedules this job.' : 'Let HIRA schedule is off for this job: schedule by hand.'}
      </p>
      <ol className="space-y-3">
        {d.rounds.map(({ round, interview, outcome, summary }) => (
          <li key={round.id} className="rounded-xl bg-canvas p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-ink">
                {round.order}. {round.name}
                {round.stage_label ? ` (${round.stage_label})` : ''}{' '}
                <span className="font-normal text-muted">
                  · {round.mode_label}, {round.duration_minutes} min
                </span>
              </p>
              <span className="text-xs font-semibold text-ink-soft">
                {outcome ? OUTCOME[outcome] : interview ? interview.status_label : 'Not started'}
              </span>
            </div>
            {interview?.starts_at && <p className="text-ink-soft">{istRange(interview.starts_at, interview.ends_at)}</p>}
            {interview && interview.interviewers.length > 0 && (
              <p className="text-muted">
                With{' '}
                {interview.interviewers
                  .filter((i) => i.status === 'assigned')
                  .map((i) => i.name)
                  .join(', ')}
                {interview.scheduled_by === 'manual' && ' (scheduled by hand)'}
              </p>
            )}
            {interview?.status === 'pending' && <p className="text-muted">{interview.slots.length} slots offered to the candidate.</p>}
            {interview?.meeting_link && (
              <p className="text-muted">
                {interview.meeting_link.startsWith('https://meet.example/') ? 'Placeholder meeting link (simulated)' : 'Meeting link: '}
                {!interview.meeting_link.startsWith('https://meet.example/') && (
                  <a href={interview.meeting_link} className="font-semibold text-primary-strong underline" target="_blank" rel="noreferrer">
                    {interview.meeting_link}
                  </a>
                )}
              </p>
            )}
            {d.can_schedule && interview && ['pending', 'scheduled'].includes(interview.status) && interview.mode === 'video' && (
              <MeetingLink interviewId={interview.id} appId={appId} />
            )}
            {interview?.attention_label && (
              <p className="mt-1 rounded-lg bg-accent-soft px-2 py-1 text-xs font-semibold text-accent">
                Needs you: {interview.attention_label}
              </p>
            )}
            {summary && interview && ['completed', 'scheduled'].includes(interview.status) && (
              <div className="mt-2">
                <SummaryView summary={summary} />
                {summary.submitted > 0 && (
                  <Link to={`/interviews/${interview.id}/scorecard`} className="text-xs font-semibold text-primary-strong underline">
                    Read the scorecards<span className="sr-only"> for {round.name}</span>
                  </Link>
                )}
              </div>
            )}
          </li>
        ))}
      </ol>
      {propose.isError && <ErrorNote>{errorText(propose.error)}</ErrorNote>}
      {propose.isSuccess && <SuccessNote>HIRA has offered the candidate new times.</SuccessNote>}
      <div className="flex flex-wrap gap-2">
        {d.can_schedule && (
          <>
            <Button variant="secondary" onClick={() => propose.mutate()} disabled={propose.isPending}>
              Ask HIRA for slots
            </Button>
            <Button variant="ghost" onClick={() => setManual(true)}>
              Schedule by hand
            </Button>
          </>
        )}
        {d.offer && (
          <span className="flex items-center gap-2 text-sm">
            <OfferBadge offer={d.offer} />
            <Link to={`/offers/${d.offer.id}`} className="font-semibold text-primary-strong underline">
              Open offer
            </Link>
          </span>
        )}
        {canOffer && <Button onClick={() => setDrafting(true)}>Draft offer</Button>}
      </div>
      {manual && <ManualDialog data={d} appId={appId} onClose={() => setManual(false)} />}
      {drafting && <DraftOffer appId={appId} designation={jobTitle.split(' (')[0]} onClose={() => setDrafting(false)} />}
    </div>
  );
}
