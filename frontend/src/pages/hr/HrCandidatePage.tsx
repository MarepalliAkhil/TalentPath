import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { PeoplePicker } from '@/components/PeoplePicker';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { InterviewPanel } from '@/components/InterviewPanel';
import { OfferBadge } from '@/components/OfferBadge';
import { StageActions } from '@/components/pipeline';
import {
  Button,
  ErrorNote,
  PageHeader,
  PageLoader,
  SelectField,
  StatusBadge,
  SuccessNote,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { HiraAvatar } from '@/components/HiraAvatar';
import { Confetti } from '@/components/motion';
import { useDemoConfig } from '@/components/growth';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';
import type { HrCandidate, OnboardingDoc } from '@/lib/types';

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const id = `sec-${title.replace(/\W+/g, '-').toLowerCase()}`;
  return (
    <section className="glass mb-6 rounded-xl2 p-5" aria-labelledby={id}>
      <h2 id={id} className="mb-3 font-display text-xl font-semibold text-ink">
        {title}
      </h2>
      {children}
    </section>
  );
}

const DOC_STYLE: Record<string, string> = {
  pending: 'applied',
  submitted: 'shortlisted',
  approved: 'offer',
  reupload: 'rejected',
  excused: 'technical',
};

type Decision = { doc: OnboardingDoc; decision: 'approve' | 'reupload' | 'excuse' };

function ReviewDialog({ ask, appId, onClose }: { ask: Decision; appId: string; onClose: () => void }) {
  const client = useQueryClient();
  const [reason, setReason] = useState('');
  const [due, setDue] = useState('');
  const [expires, setExpires] = useState('');
  const [sure, setSure] = useState(ask.decision === 'approve');
  const review = useMutation({
    mutationFn: () =>
      api(`/onboarding/documents/${ask.doc.id}/review`, {
        method: 'POST',
        body: { decision: ask.decision, reason, due_on: due, ...(expires ? { expires_on: expires } : {}), confirm: true },
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['hr-candidate', appId] });
      void client.invalidateQueries({ queryKey: ['hr-doc-check', appId] });
      void client.invalidateQueries({ queryKey: ['hr-pipeline'] });
      onClose();
    },
    onError: () => setSure(false),
  });
  const titles = {
    approve: `Approve: ${ask.doc.label}?`,
    reupload: `Request re-upload: ${ask.doc.label}`,
    excuse: `Will submit after joining: ${ask.doc.label}`,
  };
  if (sure) {
    return (
      <ConfirmDialog
        title={ask.decision === 'approve' ? titles.approve : `${titles[ask.decision]}: are you sure?`}
        busy={review.isPending}
        error={review.isError ? errorText(review.error) : undefined}
        onCancel={onClose}
        onConfirm={() => review.mutate()}
      >
        {ask.decision === 'reupload'
          ? 'The candidate gets an email with your reason.'
          : ask.decision === 'excuse'
            ? 'It stays on their joining checklist with the due date.'
            : 'This document is then final.'}
        {ask.decision === 'approve' && (
          <div className="mt-3">
            <TextField
              label="Expiry date (optional)"
              type="date"
              value={expires}
              onChange={(e) => setExpires(e.target.value)}
              hint="For a passport or visa: the compliance list warns 60 days before it expires."
            />
          </div>
        )}
      </ConfirmDialog>
    );
  }
  return (
    <ConfirmDialog title={titles[ask.decision]} okLabel="Continue" onCancel={onClose} onConfirm={() => setSure(true)}>
      <div className="flex flex-col gap-3">
        {review.isError && <ErrorNote>{errorText(review.error)}</ErrorNote>}
        <TextAreaField
          label={ask.decision === 'reupload' ? 'What should the candidate fix?' : 'Why it can come after joining'}
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="At least 10 characters."
        />
        {ask.decision === 'excuse' && <TextField label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} />}
      </div>
    </ConfirmDialog>
  );
}

function Documents({ data, appId }: { data: HrCandidate; appId: string }) {
  const [ask, setAsk] = useState<Decision | null>(null);
  const open = data.application.status === 'onboarding';
  return (
    <>
      <p className="mb-3 text-sm text-ink-soft">
        {data.documents_summary.resolved} of {data.documents_summary.total} approved or allowed after joining. ID and account numbers are
        only ever shown masked.
      </p>
      <ul className="flex flex-col gap-3">
        {data.documents.map((doc) => (
          <li key={doc.id} className="rounded-xl bg-canvas p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-ink">{doc.label}</p>
              <StatusBadge status={DOC_STYLE[doc.status] ?? 'applied'} label={doc.status_label} />
            </div>
            {doc.id_number_masked && (
              <p className="text-muted">
                {doc.id_type_label || 'Number'}: {doc.id_number_masked}
              </p>
            )}
            {doc.bank && (
              <p className="text-muted">
                {doc.bank.holder} · {doc.bank.bank} · IFSC {doc.bank.ifsc} · account {doc.bank.account_masked}
              </p>
            )}
            {doc.reason && <p className="text-ink-soft">Note: {doc.reason}</p>}
            {doc.due_on && <p className="text-ink-soft">Due {formatDate(doc.due_on)}</p>}
            {doc.name_on_document && <p className="text-muted">Name typed on the form: {doc.name_on_document}</p>}
            {doc.expires_on && <p className="text-ink-soft">Expires {formatDate(doc.expires_on)}</p>}
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {doc.has_file && (
                <a
                  href={`/api/onboarding/documents/${doc.id}/file`}
                  target="_blank"
                  rel="noreferrer"
                  className="font-semibold text-primary-strong underline"
                >
                  Open the file<span className="sr-only"> ({doc.label})</span>
                </a>
              )}
              {open && doc.status === 'submitted' && (
                <>
                  <Button className="min-h-9 px-3" onClick={() => setAsk({ doc, decision: 'approve' })}>
                    Approve<span className="sr-only"> {doc.label}</span>
                  </Button>
                  <Button variant="secondary" className="min-h-9 px-3" onClick={() => setAsk({ doc, decision: 'reupload' })}>
                    Request re-upload<span className="sr-only"> of {doc.label}</span>
                  </Button>
                </>
              )}
              {open && doc.status !== 'approved' && doc.status !== 'excused' && (
                <Button variant="ghost" className="min-h-9 px-3" onClick={() => setAsk({ doc, decision: 'excuse' })}>
                  Will submit after joining<span className="sr-only"> ({doc.label})</span>
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {ask && <ReviewDialog ask={ask} appId={appId} onClose={() => setAsk(null)} />}
    </>
  );
}

interface DocFlag {
  document_id: string;
  kind: string;
  label: string;
  code: 'missing' | 'overdue' | 'wrong_type' | 'expiring' | 'expired' | 'name_mismatch';
  message: string;
}

/** Prompt 10: the document checker. Rules on the server (no AI); nothing here is sent to an AI provider. */
function DocumentCheck({ appId }: { appId: string }) {
  const check = useQuery({
    queryKey: ['hr-doc-check', appId],
    queryFn: () => api<{ flags: DocFlag[]; count: number }>(`/hr/pipeline/${appId}/document-check`),
  });
  if (check.isPending) return <p className="text-sm text-muted">Checking the documents…</p>;
  if (check.isError) return <p className="mb-3 text-sm text-muted">The document check is not available right now.</p>;
  if (check.data.count === 0) return <p className="text-sm text-ink-soft">No problems found by the document check.</p>;
  return (
    <div role="region" aria-label="Document check" className="mb-4 rounded-xl bg-warning/10 p-3 text-sm">
      <p className="mb-1 font-semibold text-ink">
        Document check: {check.data.count} {check.data.count === 1 ? 'thing' : 'things'} to look at
      </p>
      <ul className="list-disc pl-5 text-ink-soft">
        {check.data.flags.map((f, i) => (
          <li key={`${f.document_id}-${f.code}-${i}`}>{f.message}</li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-muted">Rules, not AI: file types, due dates, expiry and the name typed on each form.</p>
    </div>
  );
}

function Outcome({ appId }: { appId: string }) {
  const client = useQueryClient();
  const [outcome, setOutcome] = useState('passed');
  const [note, setNote] = useState('');
  const [sure, setSure] = useState(false);
  const save = useMutation({
    mutationFn: () => api(`/applications/${appId}/hr-outcome`, { method: 'POST', body: { outcome, note, confirm: true } }),
    onSuccess: () => {
      setSure(false);
      void client.invalidateQueries({ queryKey: ['hr-candidate', appId] });
    },
    onError: () => setSure(false),
  });
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        setSure(true);
      }}
    >
      <SelectField label="Outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
        <option value="passed">Passed</option>
        <option value="not_passed">Not passed</option>
      </SelectField>
      <TextAreaField label="Note (internal)" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
      <Button type="submit" className="self-start">
        Record the outcome
      </Button>
      {sure && (
        <ConfirmDialog
          title={`Record the HR round as ${outcome === 'passed' ? 'passed' : 'not passed'}?`}
          busy={save.isPending}
          onCancel={() => setSure(false)}
          onConfirm={() => save.mutate()}
        >
          {outcome === 'passed' ? 'You can then create the offer.' : 'You can then reject the candidate with a reason.'}
        </ConfirmDialog>
      )}
    </form>
  );
}

type Employee = { id: string; code: string; name: string };

function Complete({
  data,
  appId,
  onDone,
  fastTrack = false,
}: {
  data: HrCandidate;
  appId: string;
  onDone: (employee: Employee) => void;
  fastTrack?: boolean;
}) {
  const client = useQueryClient();
  // Demo fast track: documents still open are due after joining, then the same Complete onboarding.
  const quick = fastTrack && !data.can_complete;
  const suggested = data.default_manager ?? null;
  const [manager, setManager] = useState(suggested?.id ?? '');
  const [sure, setSure] = useState(false);
  const complete = useMutation({
    mutationFn: () =>
      api<{ employee: Employee }>(`/applications/${appId}/${quick ? 'fast-track/complete' : 'onboarding/complete'}`, {
        method: 'POST',
        // D-165: always explicit. Empty means "no reporting manager": the joiner goes to their HR contact (you).
        body: { manager_id: manager || null, confirm: true },
      }),
    onSuccess: (result) => {
      setSure(false);
      // Tell the page first: after the refetch the application is at Employee and this section unmounts.
      onDone(result.employee);
      void client.invalidateQueries({ queryKey: ['hr-candidate', appId] });
      void client.invalidateQueries({ queryKey: ['hr-pipeline'] });
      void client.invalidateQueries({ queryKey: ['onboarding'] });
    },
    onError: () => setSure(false),
  });
  return (
    <div className="flex flex-col gap-3">
      {suggested && manager !== suggested.id && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-ink-soft">
          Suggested: <strong className="text-ink">{suggested.name}</strong> (from the offer or the job)
          <Button variant="secondary" className="min-h-9 px-3" onClick={() => setManager(suggested.id)}>
            Use<span className="sr-only"> {suggested.name} as the reporting manager</span>
          </Button>
        </p>
      )}
      <PeoplePicker
        label="Reporting manager (optional)"
        kind="manager"
        value={manager}
        onChange={setManager}
        current={suggested}
        noneLabel="No reporting manager: reports to HR (you)"
        hint="You can skip this. An admin can assign or change the reporting manager later on the People page."
      />
      {complete.isError && <ErrorNote>{errorText(complete.error)}</ErrorNote>}
      <Button className="self-start" disabled={!data.can_complete && !quick} onClick={() => setSure(true)}>
        {quick ? 'Complete onboarding now (demo)' : 'Complete onboarding'}
      </Button>
      {!data.can_complete &&
        (quick ? (
          <p className="text-sm text-muted">Demo fast track: documents not yet approved become “due after joining” on the checklist.</p>
        ) : (
          <p className="text-sm text-muted">Approve or excuse every document first.</p>
        ))}
      {sure && (
        <ConfirmDialog
          title="Complete onboarding?"
          okLabel="OK, complete"
          busy={complete.isPending}
          onCancel={() => setSure(false)}
          onConfirm={() => complete.mutate()}
        >
          In one step: the employee record and ID, the employee login,{' '}
          {manager ? 'the reporting manager' : 'no reporting manager (you are their HR contact)'}, leave balances, the joining checklist
          (including any document due after joining), a buddy and the first week, and the welcome email.
          {quick && ' Demo fast track: documents not approved yet are due after joining (two weeks).'}
        </ConfirmDialog>
      )}
    </div>
  );
}

/** Demo fast track (D-168): Selected, HR round or Offer → Onboarding in one button. */
function FastTrackToOnboarding({ appId, name, onDone }: { appId: string; name: string; onDone: (text: string) => void }) {
  const client = useQueryClient();
  const [sure, setSure] = useState(false);
  const go = useMutation({
    mutationFn: () => api(`/applications/${appId}/fast-track/onboarding`, { method: 'POST', body: { confirm: true } }),
    onSuccess: () => {
      setSure(false);
      onDone(`${name} is at Onboarding. Their offer letter is in their account; Complete onboarding is below.`);
      void client.invalidateQueries({ queryKey: ['hr-candidate', appId] });
      void client.invalidateQueries({ queryKey: ['hr-pipeline'] });
      void client.invalidateQueries({ queryKey: ['application-interviews', appId] });
    },
    onError: () => setSure(false),
  });
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-ink-soft">
        Demo only: skip the HR round and the offer steps. The HR round is recorded as passed, an offer with the job’s terms is created,
        approved, sent and accepted, and the joining documents are listed. Every skipped step is in the audit log.
      </p>
      {go.isError && <ErrorNote>{errorText(go.error)}</ErrorNote>}
      <Button className="self-start" onClick={() => setSure(true)}>
        Move to Onboarding (demo)
      </Button>
      {sure && (
        <ConfirmDialog
          title={`Move ${name} to Onboarding?`}
          okLabel="OK, move"
          busy={go.isPending}
          onCancel={() => setSure(false)}
          onConfirm={() => go.mutate()}
        >
          Demo fast track: the HR round, the offer approvals and the candidate’s acceptance are skipped. The candidate gets the offer letter
          and the onboarding email.
        </ConfirmDialog>
      )}
    </div>
  );
}

/** One candidate from Selected to Employee, for HR (Prompt 2). */
export function HrCandidatePage() {
  const { id = '' } = useParams();
  const data = useQuery({ queryKey: ['hr-candidate', id], queryFn: () => api<HrCandidate>(`/hr/pipeline/${id}`) });
  const demo = useDemoConfig();
  const [done, setDone] = useState('');
  const [employee, setEmployee] = useState<Employee | null>(null);
  useDocumentTitle('Candidate · HR');
  if (data.isPending) return <PageLoader />;
  if (data.isError || !data.data) return <ErrorNote>{data.error ? errorText(data.error) : 'We could not load this candidate.'}</ErrorNote>;
  const d = data.data;
  const app = d.application;
  const fastTrack = Boolean(demo.data?.fast_track);
  const name = app.blind || !app.candidate.full_name ? app.candidate.code : app.candidate.full_name;
  return (
    <>
      <PageHeader
        title={name}
        intro={`${app.job.title}${d.company ? ` · ${d.company}` : ''}`}
        actions={
          <Link to="/hr/pipeline" className="text-sm font-semibold text-primary-strong underline">
            Back to the pipeline
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <StatusBadge status={app.status} label={app.status_label} />
        {d.assignment && (
          <span className="text-sm text-ink-soft">
            Assignment {d.assignment.percent}%{d.assignment.passed ? ' (above the pass mark)' : ''}
          </span>
        )}
      </div>
      {done && <SuccessNote>{done}</SuccessNote>}
      {employee && <Confetti />}
      {employee && (
        <SuccessNote>
          <span className="float-left mr-3">
            <HiraAvatar pose="celebrate" size={48} />
          </span>
          {employee.name} is now an employee: {employee.code}. The welcome email is on its way.{' '}
          <Link to={`/onboarding/${employee.id}`} className="font-semibold underline">
            See the onboarding checklist
          </Link>
        </SuccessNote>
      )}
      <div className="mb-6">
        <StageActions app={app} hideVia onDone={setDone} />
      </div>
      {fastTrack && ['selected', 'hr_round', 'offer'].includes(app.status) && (
        <Section title="Demo fast track">
          <FastTrackToOnboarding appId={app.id} name={app.candidate.full_name || app.candidate.code} onDone={setDone} />
        </Section>
      )}
      {['selected', 'hr_round', 'offer', 'onboarding', 'hired'].includes(app.status) && (
        <Section title="Interviews">
          <InterviewPanel appId={app.id} jobTitle={app.job.title} canOffer={d.can_create_offer} />
        </Section>
      )}
      {app.status === 'hr_round' && (
        <Section title="HR round outcome">
          {d.hr_outcome.outcome ? (
            <p className="mb-3 text-sm text-ink-soft">
              Recorded: {d.hr_outcome.outcome === 'passed' ? 'passed' : 'not passed'}
              {d.hr_outcome.by ? ` by ${d.hr_outcome.by}` : ''}
              {d.hr_outcome.note ? `. ${d.hr_outcome.note}` : '.'}
            </p>
          ) : null}
          {d.can_record_outcome ? (
            <Outcome appId={app.id} />
          ) : (
            <p className="text-sm text-muted">Record the outcome after the HR round has taken place.</p>
          )}
        </Section>
      )}
      {d.offer && (
        <Section title="Offer">
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <OfferBadge offer={d.offer} />
            <Link to={`/offers/${d.offer.id}`} className="font-semibold text-primary-strong underline">
              Open the offer (approvals, letter, Send offer)
            </Link>
          </p>
        </Section>
      )}
      {d.documents.length > 0 && (
        <Section title="Joining documents">
          {app.status === 'onboarding' && <DocumentCheck appId={app.id} />}
          <Documents data={d} appId={app.id} />
        </Section>
      )}
      {app.status === 'onboarding' && (
        <Section title="Complete onboarding">
          <Complete data={d} appId={app.id} onDone={setEmployee} fastTrack={fastTrack} />
        </Section>
      )}
    </>
  );
}
