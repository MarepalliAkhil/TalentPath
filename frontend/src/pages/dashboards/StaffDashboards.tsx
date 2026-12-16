import { Link } from 'react-router-dom';
import { DashboardBody, DashboardFrame, DashboardStatus, type QuickAction } from '@/components/Dashboard';
import { useDashboard } from '@/lib/dashboard';
import { Icon } from '@/components/Icon';
import { StatusBadge, buttonClass } from '@/components/ui';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { Workload } from '@/pages/team/TeamInsightsPage';

/* Recruiter, HR and manager dashboards (D-164). Everything comes from GET /api/dashboard/home, which is scoped
   like the full pages: recruiters their own jobs, managers their own team, HR the whole organisation. */

const TIME = new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const DAY = new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' });

// ---------------------------------------------------------------- recruiter
const RECRUITER_QUICK: QuickAction[] = [
  { to: '/recruiter/jobs/new', label: 'Post a job (JD writer)', icon: 'plus' },
  { to: '/recruiter/jobs', label: 'My jobs', icon: 'briefcase' },
  { to: '/interviews', label: 'My interviews', icon: 'calendar' },
  { to: '/interviews/availability', label: 'My availability', icon: 'clock' },
  { to: '/hira', label: 'HIRA activity', icon: 'sparkle' },
  { to: '/offers', label: 'Offers', icon: 'document' },
  { to: '/analytics', label: 'Hiring analytics', icon: 'chart' },
  { to: '/leave', label: 'Apply for leave', icon: 'sun' },
  { to: '/attendance', label: 'Attendance', icon: 'check' },
  { to: '/payroll', label: 'Payroll', icon: 'scale' },
  { to: '/performance', label: 'Goals and reviews', icon: 'compass' },
  { to: '/notifications', label: 'Notifications', icon: 'bell' },
];

interface TimelineItem {
  id: string;
  starts_at: string;
  ends_at: string | null;
  candidate: string;
  job: string;
  round: string;
  mode: string;
}

interface JobRow {
  id: string;
  title: string;
  status: string;
  status_label: string;
  applications: number;
  new: number;
}

function TodayInterviews({ items }: { items: TimelineItem[] }) {
  return (
    <section aria-labelledby="today-interviews-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="today-interviews-heading" className="font-display text-xl font-semibold text-ink">
        Today&apos;s interviews
      </h2>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted">
          No interviews today.{' '}
          <Link to="/interviews" className="font-semibold text-primary-strong underline">
            See your schedule
          </Link>
        </p>
      ) : (
        <ol className="mt-3 flex flex-col gap-2 border-l-2 border-lime/70 pl-4">
          {items.map((iv) => (
            <li key={iv.id} className="text-sm">
              <time className="font-semibold tabular-nums text-ink" dateTime={iv.starts_at}>
                {TIME.format(new Date(iv.starts_at))}
              </time>{' '}
              <span className="text-ink">
                {iv.candidate} · {iv.round}
              </span>
              <span className="block text-ink-soft">
                {iv.job} · {iv.mode.replace('_', ' ')}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/**
 * Jobs with links to their board and candidates (D-172). Recruiters see the jobs they posted;
 * hiring managers see the published jobs assigned to them, so the board is one tap away on any
 * screen. Below `sm` the status and counts fold into a line under the title so the links stay on
 * screen without sideways scrolling; wider screens keep the full table.
 */
function JobsTable({ jobs, variant }: { jobs: JobRow[]; variant: 'recruiter' | 'manager' }) {
  const recruiter = variant === 'recruiter';
  const headingId = recruiter ? 'my-jobs-heading' : 'assigned-jobs-heading';
  const heading = recruiter ? 'My jobs' : 'Jobs assigned to you';
  return (
    <section aria-labelledby={headingId} className="mb-8">
      <div className="mb-3 flex items-end justify-between">
        <h2 id={headingId} className="font-display text-xl font-semibold text-ink">
          {heading}
        </h2>
        {recruiter && (
          <Link to="/recruiter/jobs" className="text-sm font-semibold text-primary-strong hover:underline">
            See all
          </Link>
        )}
      </div>
      {jobs.length === 0 ? (
        recruiter ? (
          <p className="glass rounded-xl2 p-4 text-sm text-muted">
            No jobs yet.{' '}
            <Link to="/recruiter/jobs/new" className="font-semibold text-primary-strong underline">
              Post your first job
            </Link>{' '}
            with the JD writer.
          </p>
        ) : (
          <p className="glass rounded-xl2 p-4 text-sm text-muted">
            No published jobs are assigned to you yet. When a recruiter names you as the hiring manager, the job appears here with its
            board.
          </p>
        )
      ) : (
        <div
          className="glass-strong overflow-x-auto rounded-xl2"
          role="region"
          aria-label={recruiter ? 'My jobs table' : 'Jobs assigned to you table'}
          tabIndex={0}
        >
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-ink/10 text-muted">
                <th scope="col" className="px-4 py-2 font-semibold">
                  Job
                </th>
                <th scope="col" className="hidden px-4 py-2 font-semibold sm:table-cell">
                  Status
                </th>
                <th scope="col" className="hidden px-4 py-2 font-semibold sm:table-cell">
                  Applicants
                </th>
                <th scope="col" className="hidden px-4 py-2 font-semibold sm:table-cell">
                  New
                </th>
                <th scope="col" className="px-4 py-2 font-semibold">
                  <span className="sr-only">Links</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.id} className="border-b border-ink/5">
                  <th scope="row" className="px-4 py-2 font-medium text-ink">
                    {j.title}
                    <span className="mt-1 block text-xs font-normal text-ink-soft sm:hidden">
                      {j.status_label} · {j.applications} applicant{j.applications === 1 ? '' : 's'} · {j.new} new
                    </span>
                  </th>
                  <td className="hidden px-4 py-2 sm:table-cell">
                    <StatusBadge status={j.status} label={j.status_label} />
                  </td>
                  <td className="hidden px-4 py-2 tabular-nums sm:table-cell">{j.applications}</td>
                  <td className="hidden px-4 py-2 tabular-nums sm:table-cell">{j.new}</td>
                  <td className="px-4 py-2">
                    <span className="flex flex-col gap-1 sm:flex-row sm:flex-wrap sm:gap-3 sm:whitespace-nowrap">
                      <Link to={`/recruiter/jobs/${j.id}/board`} className="font-semibold text-primary-strong underline">
                        Board<span className="sr-only"> for {j.title}</span>
                      </Link>
                      <Link to={`/recruiter/jobs/${j.id}/applications`} className="font-semibold text-primary-strong underline">
                        Candidates<span className="sr-only"> for {j.title}</span>
                      </Link>
                      {recruiter && (
                        <Link to={`/recruiter/jobs/${j.id}/edit`} className="font-semibold text-primary-strong underline">
                          Edit with JD writer<span className="sr-only">: {j.title}</span>
                        </Link>
                      )}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function RecruiterDashboard() {
  useDocumentTitle('Hiring overview');
  const query = useDashboard();
  const d = query.data;
  return (
    <DashboardFrame
      title="Hiring overview"
      actions={
        <Link to="/recruiter/jobs/new" className={buttonClass('primary')}>
          <Icon name="plus" className="h-4 w-4" /> Post a job
        </Link>
      }
    >
      <DashboardStatus query={query} />
      {d && (
        <DashboardBody
          data={d}
          quick={RECRUITER_QUICK}
          needsEmpty="New applicants, assignments to mark and interviews to schedule appear here."
          between={<TodayInterviews items={(d.extra.today as TimelineItem[]) ?? []} />}
          after={<JobsTable variant="recruiter" jobs={(d.extra.jobs as JobRow[]) ?? []} />}
        />
      )}
    </DashboardFrame>
  );
}

// ---------------------------------------------------------------- HR
const HR_QUICK: QuickAction[] = [
  { to: '/hr/pipeline', label: 'Sent to HR', icon: 'layers' },
  { to: '/offers', label: 'Offers', icon: 'document' },
  { to: '/onboarding', label: 'Onboarding', icon: 'clipboard' },
  { to: '/hr/compliance', label: 'Compliance', icon: 'shield' },
  { to: '/leave/approvals', label: 'Approvals', icon: 'check' },
  { to: '/team-calendar', label: 'Team calendar', icon: 'calendar' },
  { to: '/hr/policies', label: 'Handbook assistant', icon: 'sparkle' },
  { to: '/analytics', label: 'Analytics', icon: 'chart' },
  { to: '/hr/tickets', label: 'Questions for HR', icon: 'chat' },
  { to: '/payroll', label: 'Payroll approvals', icon: 'scale' },
  { to: '/performance', label: 'Reviews and calibration', icon: 'compass' },
  { to: '/hr/settings', label: 'HR settings', icon: 'building' },
];

interface Joiner {
  id: string;
  name: string;
  designation: string;
  joined_on: string;
}

function Joiners({ items }: { items: Joiner[] }) {
  return (
    <section aria-labelledby="joiners-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="joiners-heading" className="font-display text-xl font-semibold text-ink">
        Upcoming joiners
      </h2>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted">Nobody is joining in the next six weeks.</p>
      ) : (
        <ul className="mt-3 grid gap-2 sm:grid-cols-2">
          {items.map((j) => (
            <li key={j.id} className="flex items-center gap-3 rounded-xl bg-canvas/60 p-3 text-sm">
              <span className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-xl bg-midnight text-[#FFFFFF]">
                <span className="text-[10px] uppercase">{DAY.format(new Date(j.joined_on)).split(' ')[0]}</span>
                <span className="font-display font-semibold">{new Date(j.joined_on).getDate()}</span>
              </span>
              <span>
                <span className="block font-semibold text-ink">{j.name}</span>
                <span className="text-ink-soft">
                  {j.designation} · joins {formatDate(j.joined_on)}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function HrDashboard() {
  useDocumentTitle('HR overview');
  const query = useDashboard();
  const d = query.data;
  return (
    <DashboardFrame
      title="HR overview"
      actions={
        <Link to="/hr/pipeline" className={buttonClass('primary')}>
          Open the HR pipeline
        </Link>
      }
    >
      <DashboardStatus query={query} />
      {d && (
        <DashboardBody
          data={d}
          quick={HR_QUICK}
          needsEmpty="HR rounds to schedule, offers to approve and documents to review appear here."
          between={<Joiners items={(d.extra.joiners as Joiner[]) ?? []} />}
        />
      )}
    </DashboardFrame>
  );
}

// ---------------------------------------------------------------- manager
const MANAGER_QUICK: QuickAction[] = [
  { to: '/leave/approvals', label: 'Approvals', icon: 'check' },
  { to: '/team-calendar', label: 'Team calendar', icon: 'calendar' },
  { to: '/performance', label: 'Goals and reviews', icon: 'compass' },
  { to: '/payroll', label: 'Prepare payroll', icon: 'scale' },
  { to: '/team/insights', label: 'Team analytics', icon: 'chart' },
  { to: '/attendance', label: 'Team attendance', icon: 'users' },
  { to: '/interviews', label: 'My interviews', icon: 'calendar' },
  { to: '/offers', label: 'Offers to approve', icon: 'document' },
  { to: '/analytics', label: 'Hiring analytics', icon: 'layers' },
  { to: '/leave', label: 'My leave', icon: 'sun' },
  { to: '/worktime', label: 'Work time', icon: 'clock' },
  { to: '/notifications', label: 'Notifications', icon: 'bell' },
];

interface Presence {
  office: number;
  remote: number;
  on_leave: number;
  absent: number;
  people: { name: string; state: string; first_login: string | null }[];
}

interface WeekDay {
  date: string;
  away: { name: string; pending: boolean }[];
  clash: boolean;
}

const STATE_LABEL: Record<string, string> = { office: 'In the office', remote: 'Remote', on_leave: 'On leave', absent: 'Not checked in' };

function TeamToday({ presence }: { presence: Presence }) {
  const tiles = [
    ['office', 'In the office'],
    ['remote', 'Remote'],
    ['on_leave', 'On leave'],
    ['absent', 'Not checked in'],
  ] as const;
  return (
    <section aria-labelledby="presence-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="presence-heading" className="font-display text-xl font-semibold text-ink">
        Team presence today
      </h2>
      <ul className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {tiles.map(([key, label]) => (
          <li key={key} className="rounded-xl bg-canvas/60 p-3">
            <p className="text-xs text-muted">{label}</p>
            <p className="font-display text-2xl font-semibold tabular-nums text-ink">{presence[key]}</p>
          </li>
        ))}
      </ul>
      {presence.people.length > 0 ? (
        <ul className="mt-3 grid gap-x-10 gap-y-1 text-sm sm:grid-cols-2">
          {presence.people.map((p) => (
            <li key={p.name} className="flex justify-between gap-2 border-b border-ink/5 py-1">
              <span className="text-ink">{p.name}</span>
              <span className="text-ink-soft">
                {STATE_LABEL[p.state] ?? p.state}
                {p.first_login && ` · first login ${p.first_login}`}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-muted">Nobody reports to you yet.</p>
      )}
    </section>
  );
}

function WeekCalendar({ days }: { days: WeekDay[] }) {
  return (
    <section aria-labelledby="week-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="week-heading" className="font-display text-xl font-semibold text-ink">
        This week
      </h2>
      <ol className="mt-3 grid gap-2 sm:grid-cols-7">
        {days.map((d) => (
          <li key={d.date} className={`rounded-xl p-2 text-sm ${d.clash ? 'bg-warning-soft ring-1 ring-warning/40' : 'bg-canvas/60'}`}>
            <p className="font-semibold text-ink">{DAY.format(new Date(d.date))}</p>
            {d.clash && <p className="text-xs font-semibold text-warning">Clash: {d.away.length} away</p>}
            {d.away.length === 0 ? (
              <p className="text-xs text-muted">Everyone in</p>
            ) : (
              <ul className="mt-1 text-xs text-ink-soft">
                {d.away.map((p) => (
                  <li key={p.name}>
                    {p.name}
                    {p.pending && ' (asked)'}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

export function ManagerDashboard() {
  useDocumentTitle('Team overview');
  const query = useDashboard();
  const d = query.data;
  return (
    <DashboardFrame
      title="Team overview"
      actions={
        <Link to="/leave/approvals" className={buttonClass('primary')}>
          Open approvals
        </Link>
      }
    >
      <DashboardStatus query={query} />
      {d && (
        <DashboardBody
          data={d}
          quick={MANAGER_QUICK}
          needsEmpty="Leave, attendance corrections, scorecards and reviews waiting for you appear here."
          before={d.extra.presence ? <TeamToday presence={d.extra.presence as Presence} /> : null}
          between={
            <>
              <WeekCalendar days={(d.extra.week as WeekDay[]) ?? []} />
              <Workload />
            </>
          }
          after={<JobsTable variant="manager" jobs={(d.extra.jobs as JobRow[]) ?? []} />}
        />
      )}
    </DashboardFrame>
  );
}
