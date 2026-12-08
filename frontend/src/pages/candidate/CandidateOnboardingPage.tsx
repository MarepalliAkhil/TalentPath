import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, SelectField, StatusBadge, SuccessNote, TextField } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { MyDocuments, OnboardingDoc } from '@/lib/types';
import { HiraAvatar } from '@/components/HiraAvatar';

const DOC_STYLE: Record<string, string> = {
  pending: 'applied',
  submitted: 'shortlisted',
  approved: 'offer',
  reupload: 'rejected',
  excused: 'technical',
};

const MAX_BYTES = 5 * 1024 * 1024;
const ACCEPT = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png';

function errorOf(err: unknown): { message: string; fields: Record<string, string> } {
  if (err instanceof ApiError) return { message: err.message, fields: err.fieldErrors };
  return { message: 'Something went wrong. Please try again.', fields: {} };
}

function BankForm({ doc, onSaved }: { doc: OnboardingDoc; onSaved: () => void }) {
  const [holder, setHolder] = useState(doc.bank?.holder ?? '');
  const [bank, setBank] = useState(doc.bank?.bank ?? '');
  const [ifsc, setIfsc] = useState(doc.bank?.ifsc ?? '');
  const [account, setAccount] = useState('');
  const save = useMutation({
    mutationFn: () => api(`/onboarding/documents/${doc.id}`, { method: 'POST', body: { holder, bank, ifsc, account } }),
    onSuccess: () => {
      setAccount('');
      onSaved();
    },
  });
  const err = save.isError ? errorOf(save.error) : null;
  return (
    <form
      className="mt-3 grid gap-3 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextField
        label="Account holder name"
        value={holder}
        onChange={(e) => setHolder(e.target.value)}
        error={err?.fields.holder}
        required
      />
      <TextField label="Bank name" value={bank} onChange={(e) => setBank(e.target.value)} error={err?.fields.bank} required />
      <TextField
        label="IFSC"
        value={ifsc}
        onChange={(e) => setIfsc(e.target.value.toUpperCase())}
        error={err?.fields.ifsc}
        hint="11 characters, for example SBIN0001234."
        required
      />
      <TextField
        label="Account number"
        inputMode="numeric"
        autoComplete="off"
        value={account}
        onChange={(e) => setAccount(e.target.value)}
        error={err?.fields.account}
        hint={doc.bank?.account_masked ? `Saved as ${doc.bank.account_masked}. Stored encrypted.` : 'Stored encrypted; shown masked only.'}
        required
      />
      {err && !Object.keys(err.fields).length && (
        <div className="sm:col-span-2">
          <ErrorNote>{err.message}</ErrorNote>
        </div>
      )}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? 'Saving…' : 'Save bank details'}
      </Button>
    </form>
  );
}

function UploadForm({ doc, idTypes, onSaved }: { doc: OnboardingDoc; idTypes: { value: string; label: string }[]; onSaved: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [idType, setIdType] = useState(doc.id_type || (doc.kind === 'photo_id' ? (idTypes[0]?.value ?? '') : ''));
  const [idNumber, setIdNumber] = useState('');
  const [nameOnDoc, setNameOnDoc] = useState(doc.name_on_document ?? '');
  const [local, setLocal] = useState('');
  const asksName = doc.kind !== 'passport_photo';
  const save = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.set('file', file);
      if (doc.kind === 'photo_id') form.set('id_type', idType);
      if (doc.needs_id_number) form.set('id_number', idNumber);
      if (asksName && nameOnDoc.trim()) form.set('name_on_document', nameOnDoc.trim());
      return api(`/onboarding/documents/${doc.id}`, { method: 'POST', form });
    },
    onSuccess: () => {
      setFile(null);
      setIdNumber('');
      onSaved();
    },
  });
  const err = save.isError ? errorOf(save.error) : null;
  const inputId = `file-${doc.id}`;
  return (
    <form
      className="mt-3 flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!file) return setLocal('Choose a file first.');
        if (file.size > MAX_BYTES) return setLocal('That file is larger than 5 MB.');
        setLocal('');
        save.mutate();
      }}
    >
      <div>
        <label htmlFor={inputId} className="mb-1 block text-sm font-semibold text-ink">
          File (PDF, JPG or PNG, up to 5 MB)
        </label>
        <input
          id={inputId}
          type="file"
          accept={ACCEPT}
          className="block w-full text-sm text-ink-soft file:mr-3 file:min-h-11 file:rounded-xl file:border-0 file:bg-primary/10 file:px-4 file:font-semibold file:text-primary-strong"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </div>
      {doc.kind === 'photo_id' && (
        <SelectField label="ID type" value={idType} onChange={(e) => setIdType(e.target.value)} error={err?.fields.id_type}>
          {idTypes.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </SelectField>
      )}
      {doc.needs_id_number && (
        <TextField
          label={doc.kind === 'pan' ? 'PAN' : 'ID number'}
          autoComplete="off"
          value={idNumber}
          onChange={(e) => setIdNumber(e.target.value.toUpperCase())}
          error={err?.fields.id_number}
          hint={doc.id_number_masked ? `Saved as ${doc.id_number_masked}. Stored encrypted.` : 'Stored encrypted; shown masked only.'}
          required
        />
      )}
      {asksName && (
        <TextField
          label="Your name as written on this document"
          autoComplete="off"
          value={nameOnDoc}
          onChange={(e) => setNameOnDoc(e.target.value)}
          hint="Optional. HR checks that it matches your profile name; leave it empty if the document shows no name."
        />
      )}
      {(local || (err && !Object.keys(err.fields).length) || err?.fields.file) && (
        <ErrorNote>{local || err?.fields.file || err?.message}</ErrorNote>
      )}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? 'Uploading…' : doc.has_file ? 'Upload again' : 'Upload'}
      </Button>
    </form>
  );
}

function DocumentCard({ doc, idTypes, onSaved }: { doc: OnboardingDoc; idTypes: { value: string; label: string }[]; onSaved: () => void }) {
  return (
    <li className="glass rounded-xl2 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold text-ink">{doc.label}</h3>
        <StatusBadge status={DOC_STYLE[doc.status] ?? 'applied'} label={doc.status_label} />
      </div>
      <p className="mt-1 text-sm text-ink-soft">{doc.instructions}</p>
      {doc.filename && (
        <p className="mt-1 text-sm text-muted">
          Uploaded: {doc.filename}
          {doc.uploaded_at ? ` on ${formatDate(doc.uploaded_at)}` : ''}
          {doc.id_number_masked ? ` · ${doc.id_type_label || 'Number'} ${doc.id_number_masked}` : ''}
        </p>
      )}
      {doc.status === 'reupload' && doc.reason && (
        <p className="mt-2 rounded-xl bg-danger/10 p-2 text-sm text-ink">HR asked you to upload it again: {doc.reason}</p>
      )}
      {doc.status === 'excused' && (
        <p className="mt-2 text-sm text-ink-soft">
          You can bring this after joining{doc.due_on ? `, by ${formatDate(doc.due_on)}` : ''}. {doc.reason}
        </p>
      )}
      {doc.can_upload &&
        (doc.is_form ? <BankForm doc={doc} onSaved={onSaved} /> : <UploadForm doc={doc} idTypes={idTypes} onSaved={onSaved} />)}
    </li>
  );
}

/** The candidate's joining documents after accepting an offer (Prompt 2, section E). */
export function CandidateOnboardingPage() {
  const client = useQueryClient();
  const data = useQuery({ queryKey: ['onboarding', 'mine'], queryFn: () => api<MyDocuments>('/onboarding/documents') });
  const [saved, setSaved] = useState('');
  useDocumentTitle('Onboarding');
  if (data.isPending) return <PageLoader />;
  if (data.isError) return <ErrorNote onRetry={() => void data.refetch()}>{errorOf(data.error).message}</ErrorNote>;
  const refresh = (label: string) => {
    setSaved(`${label} sent to HR for review.`);
    void client.invalidateQueries({ queryKey: ['onboarding', 'mine'] });
    void client.invalidateQueries({ queryKey: ['my-applications'] });
  };
  const { results, id_types: idTypes } = data.data;
  return (
    <>
      <PageHeader
        title="Onboarding"
        intro="Upload your joining documents here. Files are checked, stored encrypted and seen only by HR. ID and account numbers are only ever shown masked."
        actions={<HiraAvatar pose="documents" size={72} float />}
      />
      {saved && <SuccessNote>{saved}</SuccessNote>}
      {results.length === 0 ? (
        <EmptyState title="Nothing to upload right now">
          Joining documents appear here after you accept an offer.{' '}
          <Link to="/candidate" className="font-semibold underline">
            See your applications
          </Link>
        </EmptyState>
      ) : (
        results.map((r) => (
          <section key={r.application} className="mb-8" aria-labelledby={`onb-${r.application}`}>
            <h2 id={`onb-${r.application}`} className="font-display text-xl font-semibold text-ink">
              {r.job}
              {r.company ? ` · ${r.company}` : ''}
            </h2>
            <p className="mb-3 text-sm text-ink-soft">
              {r.summary.resolved} of {r.summary.total} documents approved or allowed after joining.
              {r.summary.ready ? ' Everything is in; HR will complete your onboarding.' : ''}
            </p>
            <ul className="flex flex-col gap-4">
              {r.documents.map((doc) => (
                <DocumentCard key={doc.id} doc={doc} idTypes={idTypes} onSaved={() => refresh(doc.label)} />
              ))}
            </ul>
          </section>
        ))
      )}
    </>
  );
}
