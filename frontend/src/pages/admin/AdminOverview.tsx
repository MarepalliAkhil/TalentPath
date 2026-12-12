import { Link } from 'react-router-dom';
import { DashboardBody, DashboardFrame, DashboardStatus, type QuickAction } from '@/components/Dashboard';
import { useDashboard } from '@/lib/dashboard';
import { CountUp } from '@/components/motion';
import { DemoDataBox } from '@/components/DemoDataBox';
import { buttonClass } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';

const ROLE_LABELS: Record<string, string> = {
  candidate: 'Candidates',
  recruiter: 'Recruiters',
  manager: 'Managers',
  employee: 'Employees',
  hr: 'HR',
  admin: 'Admins',
};

const QUICK: QuickAction[] = [
  { to: '/admin/staff', label: 'Users and roles', icon: 'users' },
  { to: '/admin/org', label: 'Organisation', icon: 'building' },
  { to: '/admin/outbox', label: 'Email log', icon: 'mail' },
  { to: '/admin/ai', label: 'AI settings', icon: 'sparkle' },
  { to: '/admin/audit', label: 'Audit log', icon: 'shield' },
  { to: '/admin/reports', label: 'Reports and access review', icon: 'document' },
  { to: '/payroll', label: 'Payroll finalisation', icon: 'scale' },
  { to: '/worktime', label: 'Work time', icon: 'clock' },
];

function AiBudget({ cost, cap }: { cost: number; cap: number }) {
  const percent = cap > 0 ? Math.min(100, Math.round((cost / cap) * 100)) : 0;
  return (
    <section aria-labelledby="ai-budget-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="ai-budget-heading" className="font-display text-lg font-semibold text-ink">
        AI spending this month
      </h2>
      <p className="mt-1 text-sm text-ink-soft">
        INR {cost.toFixed(2)} of the INR {cap.toFixed(0)} monthly cap ({percent}%). HIRA switches to basic mode at the cap.
      </p>
      <div
        className="mt-2 h-2.5 overflow-hidden rounded-full bg-ink/10"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label="AI spending against the monthly cap"
      >
        <div className="h-full rounded-full bg-lime ring-1 ring-midnight/20" style={{ width: `${percent}%` }} />
      </div>
    </section>
  );
}

function Accounts({ byRole, inactive }: { byRole: Record<string, number>; inactive: number }) {
  return (
    <section aria-labelledby="accounts-heading" className="mb-8">
      <h2 id="accounts-heading" className="font-display text-xl font-semibold text-ink">
        Users by role
      </h2>
      <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {Object.keys(ROLE_LABELS).map((role) => (
          <li key={role} className="glass lift rounded-xl2 p-4">
            <p className="text-sm text-muted">{ROLE_LABELS[role]}</p>
            <p className="font-display text-2xl font-semibold tabular-nums">
              <CountUp value={byRole[role] ?? 0} />
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-muted">
        {inactive} deactivated {inactive === 1 ? 'account' : 'accounts'} (kept with their history, never deleted).
      </p>
    </section>
  );
}

/** The admin's home (D-80, D-164): accounts, sign-ins, email, AI spending and payroll locking. No hiring or candidate data. */
export function AdminOverview() {
  useDocumentTitle('Organisation overview');
  const query = useDashboard();
  const d = query.data;
  const extra = (d?.extra ?? {}) as { users_by_role?: Record<string, number>; inactive_users?: number; ai_cost?: number; ai_cap?: number };
  return (
    <DashboardFrame
      title="Organisation overview"
      actions={
        <Link to="/admin/staff" className={buttonClass('primary')}>
          Add a person
        </Link>
      }
    >
      <DashboardStatus query={query} />
      {d && (
        <DashboardBody
          data={d}
          quick={QUICK}
          needsEmpty="Payroll runs to finalise, open payroll flags and failed emails appear here."
          between={
            <>
              <AiBudget cost={extra.ai_cost ?? 0} cap={extra.ai_cap ?? 0} />
              <Accounts byRole={extra.users_by_role ?? {}} inactive={extra.inactive_users ?? 0} />
            </>
          }
          after={<DemoDataBox />}
        />
      )}
    </DashboardFrame>
  );
}
