import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, SelectField, SuccessNote, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';

type LeadStatus = 'new' | 'contacted' | 'applied' | 'not_a_fit';

interface Lead {
  id: string;
  url: string;
  title: string;
  note: string;
  status: LeadStatus;
  status_label: string;
  job: { id: string; title: string } | null;
  saved_by: string;
  invited_at: string | null;
  created_at: string;
}

interface LeadList {
  results: Lead[];
  jobs: { id: string; title: string }[];
  statuses: { value: LeadStatus; label: string }[];
}

/** "Invite to apply": a company-style invitation with the job link, after a confirmation step. */
function InviteForm({ lead, onDone }: { lead: Lead; onDone: () => void }) {
  const [email, setEmail] = useState('');
  const [confirming, setConfirming] = useState(false);
  const invite = useMutation({
    mutationFn: () => api<Lead>(`/ext/leads/${lead.id}/invite`, { method: 'POST', body: { email, confirm: true } }),
    onSuccess: onDone,
  });
  if (!lead.job) return <p className="text-xs text-muted">Link this lead to a job to invite them to apply.</p>;
  return (
    <form
      className="flex flex-col gap-2 sm:flex-row sm:items-end"
      aria-label={`Invite ${lead.title || 'this person'} to apply`}
      onSubmit={(e) => {
        e.preventDefault();
        if (confirming) invite.mutate();
        else setConfirming(true);
      }}
    >
      <div className="sm:w-72">
        <TextField
          label="Their email address"
          type="email"
          autoComplete="off"
          hint="Used for this invitation only; it is not stored."
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            setConfirming(false);
          }}
        />
      </div>
      <Button type="submit" variant={confirming ? 'primary' : 'secondary'} disabled={!email.includes('@') || invite.isPending}>
        {confirming ? `Send invitation for ${lead.job.title}` : 'Invite to apply'}
      </Button>
      {confirming && (
        <Button variant="ghost" onClick={() => setConfirming(false)}>
          Cancel
        </Button>
      )}
      {invite.isError && <ErrorNote>{errorText(invite.error)}</ErrorNote>}
    </form>
  );
}

function LeadCard({ lead, statuses }: { lead: Lead; statuses: LeadList['statuses'] }) {
  const client = useQueryClient();
  const [invited, setInvited] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ['ext-leads'] });
  const update = useMutation({
    mutationFn: (status: LeadStatus) => api<Lead>(`/ext/leads/${lead.id}`, { method: 'PATCH', body: { status } }),
    onSuccess: refresh,
  });
  return (
    <li className="glass flex flex-col gap-3 rounded-xl2 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
        <div className="mr-auto min-w-0">
          <a href={lead.url} target="_blank" rel="noopener noreferrer nofollow" className="font-semibold text-primary-strong underline">
            {lead.title || lead.url}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
          <p className="mt-0.5 break-all text-xs text-muted">{lead.url}</p>
          <p className="mt-1 text-xs text-muted">
            {lead.job ? `For ${lead.job.title}` : 'No job linked'} · saved by {lead.saved_by} on {formatDate(lead.created_at)}
            {lead.invited_at && ` · invited ${formatDate(lead.invited_at)}`}
          </p>
        </div>
        <div className="sm:w-44">
          <SelectField
            label="Status"
            value={lead.status}
            disabled={update.isPending}
            onChange={(e) => update.mutate(e.target.value as LeadStatus)}
          >
            {statuses.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </SelectField>
        </div>
      </div>
      {lead.note && <p className="text-sm text-ink">{lead.note}</p>}
      {update.isError && <ErrorNote>{errorText(update.error)}</ErrorNote>}
      {invited ? (
        <SuccessNote>Invitation sent with the job link.</SuccessNote>
      ) : (
        <InviteForm
          lead={lead}
          onDone={() => {
            setInvited(true);
            void refresh();
          }}
        />
      )}
    </li>
  );
}

/** D-175, D-178: pages saved with the browser extension's "Save page to TalentPath" (URL, title and a note only). */
export function LeadsPage() {
  useDocumentTitle('Sourcing leads');
  const [status, setStatus] = useState('');
  const [job, setJob] = useState('');
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  if (job) params.set('job', job);
  const query = params.toString();
  const leads = useQuery({
    queryKey: ['ext-leads', query],
    queryFn: () => api<LeadList>(`/ext/leads${query ? `?${query}` : ''}`),
  });
  return (
    <>
      <PageHeader
        title="Sourcing leads"
        intro="Pages saved with the TalentPath browser extension: right-click a page, Save page to TalentPath. Only the address, the page title, your note and the job are kept; the page itself is never read or stored."
      />
      {leads.data && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:w-2/3">
          <SelectField label="Show status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {leads.data.statuses.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </SelectField>
          <SelectField label="Show job" value={job} onChange={(e) => setJob(e.target.value)}>
            <option value="">All jobs</option>
            <option value="none">No job linked</option>
            {leads.data.jobs.map((j) => (
              <option key={j.id} value={j.id}>
                {j.title}
              </option>
            ))}
          </SelectField>
        </div>
      )}
      {leads.isPending && <PageLoader />}
      {leads.isError && <ErrorNote onRetry={() => void leads.refetch()}>We could not load the leads.</ErrorNote>}
      {leads.data && leads.data.results.length === 0 && (
        <EmptyState title={query ? 'No leads match' : 'No leads yet'}>
          Load the browser extension and right-click any page to save it here.
        </EmptyState>
      )}
      {leads.data && leads.data.results.length > 0 && (
        <ul className="flex flex-col gap-3" aria-label="Sourcing leads">
          {leads.data.results.map((l) => (
            <LeadCard key={l.id} lead={l} statuses={leads.data.statuses} />
          ))}
        </ul>
      )}
    </>
  );
}
