import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { EmptyState, ErrorNote, PageHeader, PageLoader, StatTile } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';

interface TrackerRow {
  kind: 'joiner' | 'employee';
  name: string;
  job: string;
  joining_date: string | null;
  pending: string[];
  reupload: string[];
  waiting_for_hr: string[];
  after_joining: { document: string; due_on: string | null }[];
  overdue_tasks: { task: string; due_on: string }[];
  link: string;
}

interface Flag {
  code: string;
  person: string;
  message: string;
  link: string;
}

interface Compliance {
  today: string;
  tracker: TrackerRow[];
  flags: Flag[];
  labels: Record<string, string>;
  counts: Record<string, number>;
}

function Line({ label, items }: { label: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <p>
      <span className="font-semibold text-ink">{label}:</span> {items.join(', ')}
    </p>
  );
}

/** Prompt 10: who is stuck in onboarding, and HR's compliance flags. Rules, not AI. */
export function HrCompliancePage() {
  useDocumentTitle('Compliance');
  const query = useQuery({ queryKey: ['hr-compliance'], queryFn: () => api<Compliance>('/hr/compliance') });
  if (query.isPending) return <PageLoader />;
  if (query.isError) return <ErrorNote onRetry={() => void query.refetch()}>We could not load the compliance list.</ErrorNote>;
  const data = query.data;
  return (
    <>
      <PageHeader
        title="Compliance"
        intro="Worked out by fixed rules every time you open this page: no AI decides anything here. Each line links to the page where you act."
      />
      <section aria-labelledby="flags-heading" className="mb-8">
        <h2 id="flags-heading" className="mb-3 font-display text-xl font-semibold text-ink">
          Flags
        </h2>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(data.labels).map(([code, label]) => (
            <StatTile key={code} label={label} value={data.counts[code] ?? 0} />
          ))}
        </div>
        {data.flags.length === 0 ? (
          <EmptyState title="No compliance flags today" />
        ) : (
          <ul className="glass divide-y divide-ink/10 rounded-xl2 px-4 text-sm">
            {data.flags.map((f, i) => (
              <li key={`${f.code}-${f.person}-${i}`} className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
                <span>
                  <span className="font-semibold text-ink">{f.person}</span>
                  <span className="text-muted"> · {data.labels[f.code] ?? f.code}</span>
                  <span className="block text-ink-soft">{f.message}</span>
                </span>
                <Link to={f.link} className="shrink-0 font-semibold text-primary-strong underline">
                  Open<span className="sr-only"> for {f.person}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="tracker-heading">
        <h2 id="tracker-heading" className="mb-3 font-display text-xl font-semibold text-ink">
          Who is stuck in onboarding
        </h2>
        {data.tracker.length === 0 ? (
          <EmptyState title="Nobody is stuck">No pending documents or overdue onboarding tasks.</EmptyState>
        ) : (
          <ul className="flex flex-col gap-3">
            {data.tracker.map((row) => (
              <li key={row.link} className="glass rounded-xl2 p-4 text-sm">
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                  <Link to={row.link} className="font-display text-lg font-semibold text-ink hover:text-primary-strong">
                    {row.name}
                  </Link>
                  <span className="text-muted">
                    {row.job}
                    {row.joining_date ? ` · joining ${formatDate(row.joining_date)}` : ''}
                  </span>
                </div>
                <div className="space-y-1 text-ink-soft">
                  <Line label="Not uploaded" items={row.pending} />
                  <Line label="Re-upload requested" items={row.reupload} />
                  <Line label="Waiting for your review" items={row.waiting_for_hr} />
                  <Line
                    label="After joining"
                    items={row.after_joining.map((a) => `${a.document}${a.due_on ? ` (due ${formatDate(a.due_on)})` : ''}`)}
                  />
                  <Line label="Overdue tasks" items={row.overdue_tasks.map((t) => `${t.task} (due ${formatDate(t.due_on)})`)} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
