import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, Navigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { DashboardBody, DashboardFrame, DashboardStatus, type QuickAction } from '@/components/Dashboard';
import { useDashboard } from '@/lib/dashboard';
import { Checklist, FirstWeek, PersonCard } from '@/components/hr';
import { Icon } from '@/components/Icon';
import { WorkloadCard } from '@/components/WorkloadCard';
import { Button, ErrorNote, buttonClass } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { assistant } from '@/lib/brand';
import { DASHBOARD_KEY } from '@/lib/dashboard';
import { formatDate } from '@/lib/format';
import type { InternalJobs } from '@/lib/growth';
import { useDocumentTitle } from '@/lib/hooks';
import type { AttendanceMe, Balances, Onboarding } from '@/lib/hr';
import { rupees, type PayrollLine } from '@/lib/payroll';

/* The employee's home (D-164): check in and out, leave, holidays, payslip, onboarding, goals and growth. */

const QUICK: QuickAction[] = [
  { to: '/leave', label: 'Apply for leave', icon: 'sun' },
  { to: '/attendance', label: 'Attendance', icon: 'check' },
  { to: '/worktime', label: 'Work time', icon: 'clock' },
  { to: '/payroll', label: 'My payslips', icon: 'scale' },
  { to: '/performance', label: 'Goals and review', icon: 'compass' },
  { to: '/career', label: 'Career map and learning', icon: 'sparkle' },
  { to: '/internal-jobs', label: 'Internal jobs', icon: 'briefcase' },
  { to: '/team-calendar', label: 'Team calendar', icon: 'calendar' },
  { to: '/hr/policies', label: 'Policies and holidays', icon: 'document' },
  { to: '/hr/tickets', label: 'Questions for HR', icon: 'chat' },
  { to: '/interviews', label: 'My interviews', icon: 'users' },
  { to: '/notifications', label: 'Notifications', icon: 'bell' },
];

function hoursToday(today: AttendanceMe['today']): string | null {
  if (!today?.check_in) return null;
  const [h1, m1] = today.check_in.split(':').map(Number);
  const end =
    today.check_out ??
    new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }).format(new Date());
  const [h2, m2] = end.split(':').map(Number);
  if ([h1, m1, h2, m2].some((n) => Number.isNaN(n))) return null;
  const minutes = Math.max(0, h2 * 60 + m2 - (h1 * 60 + m1));
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

function CheckCard() {
  const client = useQueryClient();
  const [mode, setMode] = useState<'office' | 'remote'>('office');
  const me = useQuery({ queryKey: ['attendance-me'], queryFn: () => api<AttendanceMe>('/attendance/me'), retry: false });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ['attendance-me'] });
    void client.invalidateQueries({ queryKey: DASHBOARD_KEY });
  };
  const checkIn = useMutation({ mutationFn: () => api('/attendance/check-in', { method: 'POST', body: { mode } }), onSuccess: refresh });
  const checkOut = useMutation({ mutationFn: () => api('/attendance/check-out', { method: 'POST', body: {} }), onSuccess: refresh });
  if (me.isError) return null;
  const today = me.data?.today ?? null;
  const error = checkIn.error ?? checkOut.error;
  const hours = hoursToday(today);
  return (
    <section
      aria-labelledby="check-heading"
      className="relative mb-6 min-h-36 overflow-hidden rounded-xl2 bg-midnight p-5 text-[#F2F0E9] shadow-lift sm:p-6"
    >
      <span aria-hidden="true" className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-lime/30 blur-3xl" />
      <div className="relative flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 id="check-heading" className="font-display text-2xl font-semibold text-[#FFFFFF]">
            {!today?.check_in ? 'Start your day' : today.check_out ? 'Done for today' : 'You are checked in'}
          </h2>
          <p className="mt-1 text-[#CFDDE5]">
            {today?.check_in
              ? `Checked in ${today.check_in} (${today.mode})${today.check_out ? `, out ${today.check_out}` : ''}${hours ? ` · ${hours} today` : ''}`
              : me.data
                ? `Shift ${me.data.shift.start} to ${me.data.shift.end}. No location is recorded.`
                : 'Loading today…'}
          </p>
          {me.data && !today?.check_in && (
            <fieldset className="mt-3">
              <legend className="text-sm font-medium text-[#FFFFFF]">Work mode today</legend>
              <div className="mt-1 flex gap-4">
                {(['office', 'remote'] as const).map((m) => (
                  <label key={m} className="inline-flex min-h-11 items-center gap-2 text-sm capitalize text-[#FFFFFF]">
                    <input
                      type="radio"
                      name="dash-work-mode"
                      value={m}
                      checked={mode === m}
                      onChange={() => setMode(m)}
                      className="h-4 w-4"
                    />
                    {m}
                  </label>
                ))}
              </div>
            </fieldset>
          )}
        </div>
        {me.data && !today?.check_in && (
          <Button className="min-h-14 px-8 text-base" onClick={() => checkIn.mutate()} disabled={checkIn.isPending}>
            <Icon name="check" className="h-5 w-5" /> Check in
          </Button>
        )}
        {today?.check_in && !today.check_out && (
          <Button className="min-h-14 px-8 text-base" onClick={() => checkOut.mutate()} disabled={checkOut.isPending}>
            <Icon name="logout" className="h-5 w-5" /> Check out
          </Button>
        )}
      </div>
      {error && (
        <div className="relative mt-3">
          <ErrorNote>{error instanceof ApiError ? error.message : 'Could not save. Please try again.'}</ErrorNote>
        </div>
      )}
    </section>
  );
}

function LeaveCard() {
  const balances = useQuery({ queryKey: ['leave-balances'], queryFn: () => api<Balances>('/leave/balances'), retry: false });
  const paid = balances.data?.balances.filter((b) => !b.unpaid) ?? [];
  return (
    <section aria-labelledby="leave-card-heading" className="glass rounded-xl2 p-4">
      <h2 id="leave-card-heading" className="font-display text-lg font-semibold text-ink">
        Leave balance
      </h2>
      {paid.length ? (
        <ul className="mt-2 space-y-1 text-sm">
          {paid.map((b) => (
            <li key={b.type} className="flex justify-between gap-2">
              <span className="text-ink-soft">{b.name}</span>
              <span className="font-semibold tabular-nums text-ink">{b.available ?? '–'} days</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-muted">Balances appear once HR creates your employee record.</p>
      )}
      <Link to="/leave" className={buttonClass('primary', 'mt-3 min-h-10')}>
        Apply leave
      </Link>
    </section>
  );
}

function HolidaysCard({ items }: { items: { date: string; name: string }[] }) {
  return (
    <section aria-labelledby="holidays-heading" className="glass rounded-xl2 p-4">
      <h2 id="holidays-heading" className="font-display text-lg font-semibold text-ink">
        Upcoming holidays
      </h2>
      {items.length ? (
        <ul className="mt-2 space-y-1 text-sm">
          {items.map((h) => (
            <li key={h.date} className="flex justify-between gap-2">
              <span className="text-ink">{h.name}</span>
              <span className="text-ink-soft">{formatDate(h.date)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-muted">No more holidays on your calendar this year.</p>
      )}
    </section>
  );
}

function PayslipCard() {
  const slips = useQuery({ queryKey: ['payslips'], queryFn: () => api<{ results: PayrollLine[] }>('/payroll/payslips'), retry: false });
  const latest = slips.data?.results[0] as (PayrollLine & { month_label?: string }) | undefined;
  return (
    <section aria-labelledby="payslip-card-heading" className="glass rounded-xl2 p-4">
      <h2 id="payslip-card-heading" className="font-display text-lg font-semibold text-ink">
        Latest payslip
      </h2>
      {latest ? (
        <>
          <p className="mt-1 text-sm text-ink-soft">{latest.month_label}</p>
          <p className="font-display text-2xl font-semibold tabular-nums text-ink">
            {rupees(latest.corrections_total ? latest.net_after_corrections : latest.net)}
          </p>
          <Link to={`/payroll/payslips/${latest.id}`} className={buttonClass('secondary', 'mt-3 min-h-10')}>
            Why this amount?
            <span className="sr-only">
              {' '}
              {assistant.name} explains the {latest.month_label} payslip
            </span>
          </Link>
        </>
      ) : (
        <p className="mt-1 text-sm text-muted">Your first payslip appears here once payroll is finalised.</p>
      )}
    </section>
  );
}

function OnboardingSection() {
  const query = useQuery({ queryKey: ['onboarding-me'], queryFn: () => api<Onboarding>('/onboarding/me'), retry: false });
  const data = query.data;
  if (!data || data.tasks.length === 0 || data.progress.done >= data.progress.total) return null;
  return (
    <section aria-labelledby="dash-onboarding-heading" className="mb-8">
      <h2 id="dash-onboarding-heading" className="mb-3 font-display text-xl font-semibold text-ink">
        Your onboarding: {data.progress.done} of {data.progress.total} done
      </h2>
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <div className="glass rounded-xl2 p-4">
          <Checklist data={data} queryKey={['onboarding-me']} />
        </div>
        <div className="flex flex-col gap-3">
          <PersonCard role="Your buddy" person={data.buddy} />
          <PersonCard role="Reporting manager" person={data.manager} />
          {data.first_week.length > 0 && <FirstWeek plan={data.first_week} />}
        </div>
      </div>
    </section>
  );
}

function GrowthCards({ review }: { review: { id: string; cycle: string; status_label: string } | null }) {
  const internal = useQuery({ queryKey: ['internal-jobs'], queryFn: () => api<InternalJobs>('/internal/jobs'), retry: false });
  const jobs = internal.data?.jobs.slice(0, 3) ?? [];
  return (
    <div className="mb-8 grid gap-4 md:grid-cols-2">
      <section aria-labelledby="goals-card-heading" className="glass rounded-xl2 p-4">
        <h2 id="goals-card-heading" className="font-display text-lg font-semibold text-ink">
          Goals and review
        </h2>
        {review ? (
          <p className="mt-1 text-sm text-ink-soft">
            {review.cycle}: {review.status_label}
          </p>
        ) : (
          <p className="mt-1 text-sm text-muted">No review cycle is open right now.</p>
        )}
        <Link
          to={review ? `/performance/reviews/${review.id}` : '/performance'}
          className="mt-2 inline-block text-sm font-semibold text-primary-strong underline"
        >
          Open goals and review
        </Link>
      </section>
      <section aria-labelledby="internal-card-heading" className="glass rounded-xl2 p-4">
        <h2 id="internal-card-heading" className="font-display text-lg font-semibold text-ink">
          Internal jobs and learning
        </h2>
        {jobs.length ? (
          <ul className="mt-2 space-y-1 text-sm">
            {jobs.map((j) => (
              <li key={j.id} className="flex justify-between gap-2">
                <Link to={`/career/jobs/${j.id}`} className="text-ink hover:text-primary-strong hover:underline">
                  {j.title}
                </Link>
                <span className="text-ink-soft">{j.band_label}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-sm text-muted">No internal openings match you yet.</p>
        )}
        <Link to="/career" className="mt-2 inline-block text-sm font-semibold text-primary-strong underline">
          See learning suggestions on your career map
        </Link>
      </section>
    </div>
  );
}

export function EmployeeDashboard() {
  useDocumentTitle('My workday');
  const { user } = useAuth();
  const onboarding = useQuery({ queryKey: ['onboarding-me'], queryFn: () => api<Onboarding>('/onboarding/me'), retry: false });
  const query = useDashboard();
  // First sign-in after the one-click hire: show the Welcome page once.
  if (onboarding.data?.welcome_pending) return <Navigate to="/welcome" replace />;
  const d = query.data;
  const extra = (d?.extra ?? {}) as {
    has_employee?: boolean;
    holidays?: { date: string; name: string }[];
    review?: { id: string; cycle: string; status_label: string } | null;
  };
  return (
    <DashboardFrame
      title="My workday"
      actions={
        <Link to="/leave" className={buttonClass('primary')}>
          Apply leave
        </Link>
      }
    >
      <DashboardStatus query={query} />
      {d && user && (
        <DashboardBody
          data={d}
          quick={QUICK}
          needsEmpty="Onboarding tasks, your self-review and missed check-outs appear here."
          before={
            <>
              {extra.has_employee !== false && <CheckCard />}
              <div className="mb-8 grid gap-4 md:grid-cols-3">
                <LeaveCard />
                <HolidaysCard items={extra.holidays ?? []} />
                <PayslipCard />
              </div>
              <OnboardingSection />
            </>
          }
          between={<GrowthCards review={extra.review ?? null} />}
          after={
            <div className="mb-8">
              <WorkloadCard />
            </div>
          }
        />
      )}
    </DashboardFrame>
  );
}
