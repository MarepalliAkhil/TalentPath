import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ErrorNote, PageHeader, PageLoader, StatTile, buttonClass } from '@/components/ui';
import { CountUp } from '@/components/motion';
import { AnomalyList } from '@/components/RoleSections';
import { DemoDataBox } from '@/components/DemoDataBox';
import { anomaliesFrom } from '@/lib/roleData';
import type { PayrollRun } from '@/lib/payroll';
import { api } from '@/lib/api';
import { firstName } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { Summary } from '@/lib/types';

const ROLE_LABELS: Record<string, string> = {
  candidate: 'Candidates',
  recruiter: 'Recruiters',
  manager: 'Managers',
  employee: 'Employees',
  hr: 'HR',
  admin: 'Admins',
};

const EMAIL_LABELS: Record<string, string> = { sent: 'Sent', queued: 'Queued', held: 'Held', failed: 'Failed' };

/** The admin's home (D-80): accounts and the organisation. No hiring or candidate data here. */
export function AdminOverview() {
  useDocumentTitle('Organisation overview');
  const { user } = useAuth();
  const summary = useQuery({ queryKey: ['summary'], queryFn: () => api<Summary>('/dashboard/summary') });
  // Payroll runs waiting for HR or to be locked, with their anomaly flags (admin may read this queue).
  const queue = useQuery({
    queryKey: ['payroll', 'queue'],
    queryFn: () => api<{ results: PayrollRun[] }>('/payroll/review-queue'),
    staleTime: 300_000,
    retry: false,
  });
  const s = summary.data;
  const runs = queue.data?.results ?? [];
  const flags = runs.flatMap((r) => r.flags ?? []);
  const openFlags = flags.filter((f) => f.status === 'open').length;
  const tiles: { label: string; value: number; note: string }[] = s
    ? [
        {
          label: 'Active accounts',
          value: Object.values(s.users_by_role ?? {}).reduce((a, b) => a + b, 0),
          note: 'People who can sign in',
        },
        { label: 'Emails sent', value: s.emails_by_status?.sent ?? 0, note: 'Delivered by the mail provider' },
        { label: 'Emails failed', value: s.emails_by_status?.failed ?? 0, note: 'See the email log' },
        { label: 'Payroll runs waiting', value: runs.length, note: 'For HR approval or locking' },
        { label: 'Open payroll flags', value: openFlags, note: 'Anomalies not yet decided' },
      ]
    : [];
  return (
    <>
      <PageHeader
        title="Organisation overview"
        intro={user ? `Welcome back, ${firstName(user.full_name)}. You manage accounts, roles and the organisation.` : undefined}
        actions={
          <Link to="/admin/staff" className={buttonClass('primary')}>
            Add a person
          </Link>
        }
      />
      {summary.isPending && <PageLoader />}
      {summary.isError && <ErrorNote onRetry={() => void summary.refetch()}>We could not load the overview.</ErrorNote>}
      {s && (
        <>
          <section aria-labelledby="health-heading" className="mb-8">
            <h2 id="health-heading" className="font-display text-xl font-semibold text-ink">
              System health
            </h2>
            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              {tiles.map((t) => (
                <div key={t.label} className="glass lift rounded-xl2 p-4">
                  <dt className="text-sm text-muted">{t.label}</dt>
                  <dd className="font-display text-3xl font-semibold tabular-nums text-ink">
                    <CountUp value={t.value} />
                  </dd>
                  <dd className="text-xs text-ink-soft">{t.note}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="anomaly-heading" className="mb-8">
            <h2 id="anomaly-heading" className="mb-3 font-display text-xl font-semibold text-ink">
              Anomalies
            </h2>
            <AnomalyList items={anomaliesFrom(flags, s.emails_by_status)} />
          </section>
          <DemoDataBox />
          <section aria-labelledby="accounts-heading">
            <h2 id="accounts-heading" className="font-display text-xl font-semibold text-ink">
              Active accounts
            </h2>
            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {Object.keys(ROLE_LABELS).map((role) => (
                <div key={role} className="glass lift rounded-xl2 p-4">
                  <dt className="text-sm text-muted">{ROLE_LABELS[role]}</dt>
                  <dd className="font-display text-2xl font-semibold tabular-nums">
                    <CountUp value={s.users_by_role?.[role] ?? 0} />
                  </dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 text-sm text-muted">
              {s.inactive_users ?? 0} deactivated {s.inactive_users === 1 ? 'account' : 'accounts'} (kept with their history, never
              deleted).
            </p>
          </section>
          <section aria-labelledby="email-heading" className="mt-8">
            <h2 id="email-heading" className="font-display text-xl font-semibold text-ink">
              Emails
            </h2>
            <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
              {Object.keys(EMAIL_LABELS).map((key) => (
                <StatTile key={key} label={EMAIL_LABELS[key]} value={s.emails_by_status?.[key] ?? 0} />
              ))}
            </div>
            <p className="mt-3 text-sm">
              <Link to="/admin/outbox" className="font-semibold text-primary-strong underline">
                Open the email log
              </Link>
            </p>
          </section>
        </>
      )}
    </>
  );
}
