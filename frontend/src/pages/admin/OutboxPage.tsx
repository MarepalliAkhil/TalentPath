import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card, EmptyState, ErrorNote, PageHeader, PageLoader, Pager, SelectField, buttonClass } from '@/components/ui';
import { api, qs } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';
import type { EmailItem, Paginated } from '@/lib/types';
import { EmailTimeline } from '@/components/EmailActivity';

interface EmailConfig {
  env_file_loaded: boolean;
  provider: string;
  allowlist_count: number;
  dev_worker: boolean;
  host_user?: 'set' | 'missing';
  host_password?: 'set' | 'missing';
  from_matches_account?: boolean;
  warnings: string[];
}

interface EmailLog extends Paginated<EmailItem> {
  provider: string;
  counts: Record<string, number>;
  config?: EmailConfig;
}

/** Delivery setup as the server sees it: "set" or "missing" only, never a credential. */
function SetupSummary({ config }: { config: EmailConfig }) {
  const facts = [
    `backend .env ${config.env_file_loaded ? 'loaded' : 'not found'}`,
    `provider ${config.provider}`,
    ...(config.provider === 'smtp'
      ? [
          `account ${config.host_user}`,
          `app password ${config.host_password}`,
          `sender is the account: ${config.from_matches_account ? 'yes' : 'no'}`,
        ]
      : []),
    config.allowlist_count ? `allowlist: ${config.allowlist_count}` : 'no allowlist',
    `local queue worker ${config.dev_worker ? 'on' : 'off'}`,
  ];
  return (
    <section aria-labelledby="email-setup" className="glass mb-4 rounded-xl2 p-4 text-sm">
      <h2 id="email-setup" className="font-semibold text-ink">
        Delivery setup
      </h2>
      <p className="mt-1 text-ink-soft">{facts.join(' · ')}</p>
      {config.warnings.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-warning">
          {config.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

const PROVIDERS: Record<string, string> = {
  console: 'Console: nothing is sent, each email is logged and kept here.',
  smtp: 'SMTP (Gmail App Password): real emails, within the allowlist and limits.',
  api: 'Email API (Brevo or Resend): real emails, within the allowlist and limits.',
};

interface TemplatePreview {
  template: string;
  label: string;
  subject: string;
  text: string;
  html: string;
  attachment: { name: string; content: string } | null;
}

/**
 * D-172: every candidate email template, rendered by the server with sample, fictional data. The
 * HTML is shown in a sandboxed frame (no scripts, no access to this page), at email width or phone width.
 */
function TemplatePreviews() {
  const [chosen, setChosen] = useState('');
  const [phone, setPhone] = useState(false);
  // The frame is drawn only on request: it is large, and tools that scan the page cannot enter it.
  const [open, setOpen] = useState(false);
  const previews = useQuery({
    queryKey: ['outbox-previews'],
    queryFn: () => api<{ results: TemplatePreview[] }>('/outbox/previews'),
    staleTime: 60_000,
  });
  const list = previews.data?.results ?? [];
  const current = list.find((p) => p.template === chosen) ?? list[0];
  return (
    <section aria-labelledby="email-previews" className="glass mb-6 rounded-xl2 p-4">
      <h2 id="email-previews" className="font-semibold text-ink">
        Candidate email templates
      </h2>
      <p className="mt-1 text-sm text-ink-soft">
        How each candidate email looks, in the job&apos;s fictional company name and colour. Sample data only.
      </p>
      {previews.isPending && <PageLoader />}
      {previews.isError && <ErrorNote onRetry={() => void previews.refetch()}>We could not load the template previews.</ErrorNote>}
      {current && (
        <>
          <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="max-w-sm flex-1">
              <SelectField label="Template" value={current.template} onChange={(e) => setChosen(e.target.value)}>
                {list.map((p) => (
                  <option key={p.template} value={p.template}>
                    {p.label}
                  </option>
                ))}
              </SelectField>
            </div>
            <div className="flex gap-2" role="group" aria-label="Preview width">
              <button
                type="button"
                aria-pressed={!phone}
                onClick={() => setPhone(false)}
                className={buttonClass(phone ? 'ghost' : 'secondary', 'min-h-10 px-3')}
              >
                Email width
              </button>
              <button
                type="button"
                aria-pressed={phone}
                onClick={() => setPhone(true)}
                className={buttonClass(phone ? 'secondary' : 'ghost', 'min-h-10 px-3')}
              >
                Phone width
              </button>
            </div>
          </div>
          <p className="mt-3 text-sm text-ink">
            <span className="text-muted">Subject: </span>
            <span className="font-semibold" data-testid="preview-subject">
              {current.subject}
            </span>
          </p>
          <button
            type="button"
            aria-expanded={open}
            aria-controls="email-preview-frame"
            onClick={() => setOpen((v) => !v)}
            className={buttonClass('secondary', 'mt-2 min-h-10 px-4')}
          >
            {open ? 'Hide preview' : 'Show preview'}
          </button>
          <div id="email-preview-frame">
            {open && (
              <div className="mt-2 overflow-x-auto rounded-xl bg-canvas p-2">
                <iframe
                  title={`Preview: ${current.label}`}
                  sandbox=""
                  srcDoc={current.html}
                  className="mx-auto block h-[42rem] rounded-lg border-0 bg-white"
                  style={{ width: phone ? 390 : 640, maxWidth: '100%' }}
                />
              </div>
            )}
          </div>
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer font-semibold text-primary-strong">Show the plain text</summary>
            <p className="mt-2 whitespace-pre-wrap break-words text-ink-soft">{current.text}</p>
          </details>
          {current.attachment && (
            <details className="mt-2 text-sm">
              <summary className="cursor-pointer font-semibold text-primary-strong">Attachment: {current.attachment.name}</summary>
              <pre
                tabIndex={0}
                className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-canvas p-2 text-xs text-ink-soft"
              >
                {current.attachment.content}
              </pre>
            </details>
          )}
        </>
      )}
    </section>
  );
}

const STATUS_STYLE: Record<string, string> = {
  sent: 'bg-success-soft text-success',
  queued: 'bg-warning-soft text-warning',
  held: 'bg-canvas-deep text-ink-soft',
  failed: 'bg-danger-soft text-danger',
};

/** D-175: send a failed email again (asks first). */
function RetryButton({ id }: { id: string }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const retry = useMutation({
    mutationFn: () => api(`/outbox/${id}/retry`, { method: 'POST', body: { confirm: true } }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ['outbox'] }),
  });
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {asking ? (
        <>
          <span className="text-sm text-ink">Send this email again now?</span>
          <button
            type="button"
            className={buttonClass('primary', 'min-h-10 px-3')}
            disabled={retry.isPending}
            onClick={() => retry.mutate()}
          >
            Yes, retry
          </button>
          <button type="button" className={buttonClass('ghost', 'min-h-10 px-3')} onClick={() => setAsking(false)}>
            No
          </button>
        </>
      ) : (
        <button type="button" className={buttonClass('secondary', 'min-h-10 px-3')} onClick={() => setAsking(true)}>
          Retry
        </button>
      )}
      {retry.isError && <ErrorNote>{errorText(retry.error)}</ErrorNote>}
    </div>
  );
}

/** The email log (D-86): every email, its delivery status and why anything was held or failed. */
export function OutboxPage() {
  useDocumentTitle('Email log');
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('');
  const mail = useQuery({
    queryKey: ['outbox', status, page],
    queryFn: () => api<EmailLog>(`/outbox${qs({ page, status })}`),
  });
  const data = mail.data;
  return (
    <>
      <PageHeader
        title="Email log"
        intro={data ? (PROVIDERS[data.provider] ?? data.provider) : 'Every email the platform writes, and what happened to it.'}
      />
      {data?.config && <SetupSummary config={data.config} />}
      <TemplatePreviews />
      {data && (
        <p className="mb-3 text-sm text-muted">
          {['sent', 'queued', 'held', 'failed'].map((key) => `${data.counts[key] ?? 0} ${key}`).join(' · ')}
        </p>
      )}
      <div className="mb-4 max-w-xs">
        <SelectField
          label="Show"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All emails</option>
          <option value="sent">Sent</option>
          <option value="queued">Queued</option>
          <option value="held">Held (not sent)</option>
          <option value="failed">Failed</option>
        </SelectField>
      </div>
      {mail.isPending && <PageLoader />}
      {mail.isError && <ErrorNote onRetry={() => void mail.refetch()}>We could not load the email log.</ErrorNote>}
      {data && data.results.length === 0 && (
        <EmptyState title={status ? `No ${status} emails` : 'No emails yet'}>
          Emails appear here as soon as the platform writes one.
        </EmptyState>
      )}
      <ul className="flex flex-col gap-3">
        {data?.results.map((m) => (
          <Card key={m.id} as="li">
            <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
              <h2 className="font-semibold text-ink">{m.subject}</h2>
              <span className="flex items-center gap-2 text-xs text-muted">
                {m.status && (
                  <span className={`rounded-full px-2 py-0.5 font-semibold ${STATUS_STYLE[m.status] ?? ''}`}>{m.status_label}</span>
                )}
                {new Date(m.created_at).toLocaleString('en-IN')}
              </span>
            </div>
            <p className="text-sm text-muted">
              To {m.to_email}
              {m.provider ? ` · via ${m.provider}` : ''}
              {m.attempts ? ` · ${m.attempts} ${m.attempts === 1 ? 'attempt' : 'attempts'}` : ''}
            </p>
            {m.hold_reason && (
              <p className="mt-1 text-sm text-ink-soft">{m.status === 'queued' ? m.hold_reason : `Held: ${m.hold_reason}`}</p>
            )}
            {m.last_error && <p className="mt-1 text-sm text-danger">Last error: {m.last_error}</p>}
            {m.waiting_for_quiet_hours && <p className="mt-1 text-sm text-ink-soft">Waiting for the person&apos;s quiet hours to end.</p>}
            {m.timeline && m.timeline.length > 1 && <EmailTimeline steps={m.timeline} />}
            {m.status === 'failed' && <RetryButton id={m.id} />}
            <details className="mt-2 text-sm">
              <summary className="cursor-pointer font-semibold text-primary-strong">Show the text</summary>
              <p className="mt-2 whitespace-pre-wrap break-words text-ink-soft">{m.body}</p>
            </details>
            {m.attachment && (
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer font-semibold text-primary-strong">Attachment: {m.attachment.name}</summary>
                <pre
                  tabIndex={0}
                  className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-canvas p-2 text-xs text-ink-soft"
                >
                  {m.attachment.content}
                </pre>
              </details>
            )}
          </Card>
        ))}
      </ul>
      <Pager page={page} hasNext={Boolean(data?.next)} hasPrevious={Boolean(data?.previous)} onChange={setPage} />
    </>
  );
}
