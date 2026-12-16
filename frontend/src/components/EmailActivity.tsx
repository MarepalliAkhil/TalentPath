import { useId } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ErrorNote, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';

/** D-178: one step of an email's timeline, from the provider's events webhook. */
export interface TimelineStep {
  event: string;
  label: string;
  at: string;
  note?: string;
}

interface ActivityRow {
  id: string;
  kind: string;
  label: string;
  created_at: string;
  status: string;
  status_label: string;
  timeline: TimelineStep[];
}

interface Activity {
  results: ActivityRow[];
  undeliverable: { reason: string; label: string; since: string } | null;
  opened_note: string;
}

const BAD = new Set(['hard_bounce', 'soft_bounce', 'blocked', 'failed', 'spam', 'unsubscribed', 'held']);

function time(iso: string): string {
  const d = new Date(iso);
  return `${formatDate(iso)}, ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
}

/** "Opened (approximate)" with a tooltip that works on hover, on keyboard focus and for screen readers. */
function ApproximateNote({ note }: { note: string }) {
  const id = useId();
  return (
    <span className="group relative inline-flex">
      <button
        type="button"
        aria-describedby={id}
        aria-label="Why approximate?"
        className="ml-1 inline-flex h-5 w-5 items-center justify-center rounded-full border border-current text-[10px] font-bold text-muted focus-visible:outline-2"
      >
        ?
      </button>
      <span
        id={id}
        role="tooltip"
        className="glass-strong pointer-events-none absolute bottom-full left-1/2 z-20 mb-2 w-64 -translate-x-1/2 rounded-xl p-2 text-xs font-normal text-ink opacity-0 shadow-glass transition-opacity group-focus-within:opacity-100 group-hover:opacity-100"
      >
        {note}
      </span>
    </span>
  );
}

/** Sent, Delivered, Opened (approximate), Clicked, Bounced, with times. */
export function EmailTimeline({ steps }: { steps: TimelineStep[] }) {
  if (!steps.length) return null;
  return (
    <ol className="mt-2 flex flex-wrap items-center gap-x-1 gap-y-2 text-xs" aria-label="Email activity">
      {steps.map((s, i) => (
        <li key={s.event} className="flex items-center gap-1">
          {i > 0 && (
            <span aria-hidden="true" className="text-muted">
              →
            </span>
          )}
          <span
            className={`rounded-full px-2 py-0.5 font-semibold ${BAD.has(s.event) ? 'bg-danger-soft text-danger' : 'bg-primary-soft text-ink'}`}
          >
            {s.label}
            <span className="font-normal text-muted"> · {time(s.at)}</span>
          </span>
          {s.note && <ApproximateNote note={s.note} />}
        </li>
      ))}
    </ol>
  );
}

/** D-178: emails to a candidate (about this application) or an employee, with each one's activity. */
export function EmailActivityPanel({ application, employee }: { application?: string; employee?: string }) {
  const param = application ? `application=${application}` : `employee=${employee ?? ''}`;
  const activity = useQuery({
    queryKey: ['email-activity', param],
    queryFn: () => api<Activity>(`/email/activity?${param}`),
    retry: false,
  });
  return (
    <section aria-label="Email activity" className="flex flex-col gap-2">
      <h3 className="font-semibold text-ink">Email activity</h3>
      {activity.isPending && <PageLoader />}
      {activity.isError && <ErrorNote onRetry={() => void activity.refetch()}>We could not load the email activity.</ErrorNote>}
      {activity.data?.undeliverable && (
        <p className="rounded-xl bg-warning-soft px-3 py-2 text-sm text-ink" role="note">
          {activity.data.undeliverable.reason === 'hard_bounce'
            ? 'This address bounced: emails cannot be delivered to it. Ask the person for a new address; messages still reach them in TalentPath.'
            : `${activity.data.undeliverable.label}: only essential emails (interviews and offers) are sent to this address.`}
        </p>
      )}
      {activity.data && activity.data.results.length === 0 && <p className="text-sm text-muted">No emails yet.</p>}
      {activity.data && activity.data.results.length > 0 && (
        <ul className="flex flex-col gap-2">
          {activity.data.results.map((r) => (
            <li key={r.id} className="glass-strong rounded-xl2 p-3">
              <p className="text-sm font-semibold text-ink">
                {r.label} <span className="font-normal text-muted">· {formatDate(r.created_at)}</span>
              </p>
              <EmailTimeline steps={r.timeline} />
            </li>
          ))}
        </ul>
      )}
      {activity.data && (
        <p className="text-xs text-muted">
          Opens are approximate and never used to decide anything. Without the provider&apos;s events webhook, emails show Sent or Failed
          only.
        </p>
      )}
    </section>
  );
}
