import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Dialog } from '@/components/Dialog';
import { Icon } from '@/components/Icon';
import { OfferBadge } from '@/components/OfferBadge';
import { OfferForm } from '@/components/OfferForm';
import { draftBody, draftFrom, type OfferDraft } from '@/lib/offers';
import { TermsList } from '@/components/TermsList';
import { Button, buttonClass, ErrorNote, PageHeader, PageLoader, SuccessNote, TextAreaField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { ist } from '@/lib/interviews';
import { errorText } from '@/lib/pipeline';
import type { StaffOffer } from '@/lib/types';

function ReasonDialog({
  title,
  action,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  title: string;
  action: string;
  busy: boolean;
  error: unknown;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState('');
  return (
    <Dialog title={title} onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm(reason);
        }}
        className="flex flex-col gap-3"
      >
        <TextAreaField
          label="Reason"
          rows={3}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="At least 10 characters. Recorded in the audit log."
          required
        />
        {error != null && <ErrorNote>{errorText(error)}</ErrorNote>}
        <div className="flex gap-2">
          <Button type="submit" variant="danger" disabled={busy || reason.trim().length < 10}>
            {action}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

interface LetterDraft {
  welcome_paragraph: string;
  role_summary: string;
  ai_generated: boolean;
  note: string;
}

/** Prompt 10: the welcome paragraph and role summary. Terms, pay and the legal text stay the fixed template. */
function LetterText({ offer, editable, onSaved }: { offer: StaffOffer; editable: boolean; onSaved: (o: StaffOffer) => void }) {
  const saved = offer.letter_text ?? { welcome_paragraph: '', role_summary: '' };
  const [welcome, setWelcome] = useState(saved.welcome_paragraph);
  const [role, setRole] = useState(saved.role_summary);
  const [aiNote, setAiNote] = useState('');
  const draft = useMutation({
    mutationFn: () => api<LetterDraft>(`/offers/${offer.id}/letter-draft`, { method: 'POST', body: {} }),
    onSuccess: (d) => {
      setWelcome(d.welcome_paragraph);
      setRole(d.role_summary);
      setAiNote(
        d.ai_generated ? 'Drafted by HIRA (AI). Read it and edit it before you save.' : 'A template draft. Edit it before you save.',
      );
    },
  });
  const save = useMutation({
    mutationFn: () =>
      api<StaffOffer>(`/offers/${offer.id}/letter-text`, { method: 'POST', body: { welcome_paragraph: welcome, role_summary: role } }),
    onSuccess: (data) => {
      setAiNote('');
      onSaved(data);
    },
  });
  if (!editable) {
    if (!saved.welcome_paragraph && !saved.role_summary) return null;
    return (
      <section className="glass mt-6 rounded-xl2 p-5 text-sm" aria-labelledby="letter-heading">
        <h2 id="letter-heading" className="mb-2 font-display text-xl font-semibold text-ink">
          Letter text
        </h2>
        {saved.welcome_paragraph && <p className="text-ink-soft">{saved.welcome_paragraph}</p>}
        {saved.role_summary && <p className="mt-2 text-ink-soft">{saved.role_summary}</p>}
      </section>
    );
  }
  return (
    <section className="glass mt-6 rounded-xl2 p-5" aria-labelledby="letter-heading">
      <h2 id="letter-heading" className="mb-1 font-display text-xl font-semibold text-ink">
        Letter text
      </h2>
      <p className="mb-3 text-sm text-ink-soft">
        The only free text in the letter. Designation, pay, joining date, validity and the closing come from the terms and the fixed
        template; the offer still needs approval before it is sent.
      </p>
      {aiNote && <p className="mb-2 text-sm font-semibold text-ink">{aiNote}</p>}
      <div className="flex flex-col gap-3">
        <TextAreaField label="Welcome paragraph" rows={3} maxLength={500} value={welcome} onChange={(e) => setWelcome(e.target.value)} />
        <TextAreaField label="Role summary" rows={3} maxLength={500} value={role} onChange={(e) => setRole(e.target.value)} />
        {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        {save.isSuccess && !aiNote && <SuccessNote>Saved on the draft offer.</SuccessNote>}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => draft.mutate()} disabled={draft.isPending}>
            {draft.isPending ? 'Drafting…' : 'Draft with HIRA'}
          </Button>
          <Button onClick={() => save.mutate()} disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save letter text'}
          </Button>
        </div>
      </div>
    </section>
  );
}

export function OfferDetailPage() {
  const { id = '' } = useParams();
  const client = useQueryClient();
  const offer = useQuery({ queryKey: ['offer', id], queryFn: () => api<StaffOffer>(`/offers/${id}`) });
  useDocumentTitle('Offer');
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState<'reject' | 'revoke' | null>(null);
  const update = (data: StaffOffer) => {
    client.setQueryData(['offer', id], data);
    void client.invalidateQueries({ queryKey: ['offers'] });
  };
  const act = useMutation({
    mutationFn: ({ name, reason }: { name: string; reason?: string }) =>
      api<StaffOffer>(`/offers/${id}/${name}`, {
        method: 'POST',
        // Sending moves the candidate to Offer: the API asks for the same explicit yes as the dialog.
        body: name === 'send' ? { confirm: true } : reason ? { reason } : {},
      }),
    onSuccess: (data) => {
      update(data);
      setAsking(null);
      setConfirmSend(false);
    },
  });
  const [confirmSend, setConfirmSend] = useState(false);
  const edit = useMutation({
    mutationFn: (draft: OfferDraft) => api<StaffOffer>(`/offers/${id}`, { method: 'PATCH', body: draftBody(draft) }),
    onSuccess: (data) => {
      update(data);
      setEditing(false);
    },
  });

  if (offer.isPending) return <PageLoader />;
  if (offer.isError || !offer.data) return <ErrorNote>We could not find this offer.</ErrorNote>;
  const o = offer.data;
  const who = o.candidate.full_name ?? o.candidate.code;
  const steps = [
    { label: 'Drafted', who: o.created_by, at: o.created_at, done: true },
    {
      label: 'Hiring manager approval',
      who: o.approvals.manager.name,
      at: o.approvals.manager.at,
      done: !!o.approvals.manager.at,
    },
    { label: 'HR approval', who: o.approvals.hr.name, at: o.approvals.hr.at, done: !!o.approvals.hr.at },
    { label: 'Sent to the candidate', who: null, at: o.sent_at, done: !!o.sent_at },
    { label: o.status === 'declined' ? 'Declined' : 'Accepted', who: null, at: o.responded_at, done: !!o.responded_at },
  ];

  return (
    <>
      <PageHeader
        title={`Offer: ${who}`}
        intro={`${o.job.title} · expires ${formatDate(o.expires_on)}`}
        actions={
          <Link to="/offers" className="text-sm font-semibold text-primary-strong underline">
            All offers
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <OfferBadge offer={o} />
        <a
          href={`/api/offers/${id}/letter`}
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-primary-strong underline"
        >
          <Icon name="document" className="h-4 w-4" /> {o.has_letter ? 'Offer letter (PDF)' : 'Preview the letter (PDF)'}
        </a>
      </div>
      {o.hired && (
        <SuccessNote>
          Hired: employee {o.hired.code}, joining {formatDate(o.hired.joined_on)}.{' '}
          <Link to={`/onboarding/${o.hired.employee}`} className="font-semibold underline">
            See onboarding progress
          </Link>
        </SuccessNote>
      )}
      {act.isError && !asking && <ErrorNote>{errorText(act.error)}</ErrorNote>}
      {act.isSuccess && !asking && <SuccessNote>Done: {act.data.status_label}.</SuccessNote>}
      {o.rejected && (
        <p className="mb-4 rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          Changes requested on {formatDate(o.rejected.at)}: {o.rejected.reason}
        </p>
      )}
      {o.decline_reason && <p className="mb-4 text-sm text-ink-soft">Candidate's reason for declining: {o.decline_reason}</p>}
      {o.revoke_reason && <p className="mb-4 text-sm text-ink-soft">Revoked: {o.revoke_reason}</p>}

      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <section className="glass rounded-xl2 p-5" aria-labelledby="terms-heading">
          <h2 id="terms-heading" className="mb-2 font-display text-xl font-semibold text-ink">
            Terms
          </h2>
          {editing ? (
            <OfferForm
              initial={draftFrom(o.terms, o.expires_on)}
              submitLabel="Save changes"
              busy={edit.isPending}
              error={edit.error}
              onSubmit={(draft) => edit.mutate(draft)}
              onCancel={() => setEditing(false)}
            />
          ) : (
            <TermsList terms={o.terms} />
          )}
        </section>
        <section className="glass rounded-xl2 p-5" aria-labelledby="approvals-heading">
          <h2 id="approvals-heading" className="mb-2 font-display text-xl font-semibold text-ink">
            Approvals
          </h2>
          <ol className="space-y-2 text-sm">
            {steps.map((s) => (
              <li key={s.label} className="flex items-start gap-2">
                <span
                  aria-hidden="true"
                  className={`mt-1 h-3 w-3 shrink-0 rounded-full ${s.done ? 'bg-success' : 'border border-ink/30'}`}
                />
                <span>
                  <span className="font-semibold text-ink">{s.label}</span>
                  <span className="sr-only">{s.done ? ' (done)' : ' (not yet)'}</span>
                  {s.done && (
                    <span className="block text-muted">
                      {s.who ? `${s.who}, ` : ''}
                      {ist(s.at)}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ol>
        </section>
      </div>

      {o.letter_text && <LetterText key={o.id} offer={o} editable={o.actions.edit} onSaved={update} />}

      <div className="mt-6 flex flex-wrap gap-2">
        {o.actions.edit && !editing && (
          <Button variant="secondary" onClick={() => setEditing(true)}>
            Edit terms
          </Button>
        )}
        {o.actions.submit && (
          <Button onClick={() => act.mutate({ name: 'submit' })} disabled={act.isPending}>
            Send for approval
          </Button>
        )}
        {o.actions.approve && (
          <Button onClick={() => act.mutate({ name: 'approve' })} disabled={act.isPending}>
            Approve
          </Button>
        )}
        {o.actions.reject && (
          <Button variant="ghost" onClick={() => setAsking('reject')}>
            Request changes
          </Button>
        )}
        {o.actions.send && (
          <Button onClick={() => setConfirmSend(true)} disabled={act.isPending}>
            Send offer
          </Button>
        )}
        {o.actions.onboarding && o.pipeline_link && (
          <Link to={o.pipeline_link} className={buttonClass('primary')}>
            Review documents and complete onboarding
          </Link>
        )}
        {o.actions.revoke && (
          <Button variant="ghost" onClick={() => setAsking('revoke')}>
            Revoke offer
          </Button>
        )}
      </div>
      {confirmSend && (
        <ConfirmDialog
          title={`Send the offer to ${who}?`}
          okLabel="OK, send it"
          busy={act.isPending}
          error={act.isError ? errorText(act.error) : undefined}
          onCancel={() => setConfirmSend(false)}
          onConfirm={() => act.mutate({ name: 'send' })}
        >
          They get an email and a notification with the offer letter, and the candidate moves from the HR round to Offer.
        </ConfirmDialog>
      )}
      {asking && (
        <ReasonDialog
          title={asking === 'reject' ? 'Request changes' : 'Revoke this offer?'}
          action={asking === 'reject' ? 'Request changes' : 'Revoke'}
          busy={act.isPending}
          error={act.error}
          onConfirm={(reason) => act.mutate({ name: asking, reason })}
          onClose={() => setAsking(null)}
        />
      )}
    </>
  );
}
