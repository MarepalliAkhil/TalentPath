import { useEffect, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { BriefingCard, DashboardFrame, KpiTiles, NeedsYou, QuickActions, RecentActivity, type QuickAction } from '@/components/Dashboard';
import { useDashboard } from '@/lib/dashboard';
import { Icon } from '@/components/Icon';
import { CompletenessRing, TodayCard } from '@/components/RoleSections';
import { Button, EmptyState, ErrorNote, PageLoader, StatusBadge, SuccessNote, buttonClass } from '@/components/ui';
import { api } from '@/lib/api';
import { useAuth } from '@/auth/AuthContext';
import { formatDate } from '@/lib/format';
import type { MapJob } from '@/lib/growth';
import { useDocumentTitle } from '@/lib/hooks';
import { profileChecklist } from '@/lib/roleData';
import type { CandidateApplication, Paginated, ProfileData } from '@/lib/types';
import { MyInterviews, MyOffers } from './CandidateHiring';

const QUICK: QuickAction[] = [
  { to: '/jobs', label: 'Browse jobs', icon: 'search' },
  { to: '/career', label: 'Career map and resume feedback', icon: 'compass' },
  { to: '/practice', label: 'Mock interview', icon: 'mic' },
  { to: '/candidate/onboarding', label: 'Joining documents', icon: 'clipboard' },
  { to: '/hr/tickets', label: 'Questions for HR', icon: 'chat' },
  { to: '/profile', label: 'My profile', icon: 'user' },
];

/** Candidate-safe step names: no internal stages such as "Selected" (Prompt 2). */
const STEPS: { key: string; label: string; stages: string[] }[] = [
  { key: 'applied', label: 'Applied', stages: ['applied'] },
  { key: 'review', label: 'Review', stages: ['shortlisted'] },
  { key: 'assignment', label: 'Assignment', stages: ['assignment'] },
  { key: 'interview', label: 'Interview', stages: ['technical', 'selected'] },
  { key: 'hr', label: 'HR round', stages: ['hr_round'] },
  { key: 'offer', label: 'Offer', stages: ['offer'] },
  { key: 'joining', label: 'Joining', stages: ['onboarding'] },
  { key: 'employee', label: 'Employee', stages: ['hired'] },
];

function Progress({ status }: { status: string }) {
  const index = STEPS.findIndex((s) => s.stages.includes(status));
  if (index < 0) return null;
  return (
    <ol className="mt-4 grid grid-cols-8 gap-1" aria-label="Application progress">
      {STEPS.map((step, i) => (
        <li key={step.key} className="flex flex-col gap-1">
          <span
            className={`rounded-full ${i === index ? 'h-2.5 bg-lime ring-2 ring-midnight/40' : i < index ? 'h-1.5 bg-lime ring-1 ring-midnight/20' : 'h-1.5 bg-ink/10'}`}
            aria-hidden="true"
          />
          <span className={`text-[11px] leading-tight ${i === index ? 'font-semibold text-ink' : 'text-muted'}`}>
            {step.label}
            {i === index && <span className="sr-only"> (current step)</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

function AssignmentNote({ app }: { app: CandidateApplication }) {
  const a = app.assignment;
  if (!a) return null;
  const text: Record<string, string> = {
    before: `Your assignment opens ${a.window_label}. It takes ${a.duration_minutes} minutes once you start.`,
    open: `Your assignment is open now (until the window closes: ${a.window_label}). It takes ${a.duration_minutes} minutes once you start.`,
    in_progress: 'You started your assignment. Go back to it before the timer runs out.',
    submitted: 'Assignment submitted. Thank you: the recruiter reviews it next.',
    missed: 'The assignment window has closed.',
    closed: 'The assignment is closed.',
  };
  return (
    <div className="mt-4 rounded-xl bg-primary-soft px-4 py-3 text-sm text-primary-strong">
      <p>{text[a.state]}</p>
      {a.link && (
        <Link to={a.link} className="mt-2 inline-flex font-semibold underline">
          {a.state === 'in_progress' ? 'Continue the assignment' : 'Open the assignment'}
        </Link>
      )}
    </div>
  );
}

function ApplicationRow({ app }: { app: CandidateApplication }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const withdraw = useMutation({
    mutationFn: () => api(`/applications/${app.id}/withdraw`, { method: 'POST' }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['my-applications'] }),
  });
  return (
    <li id={`application-${app.id}`} className="glass section-anchor rounded-xl2 p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h3 className="font-display text-lg font-semibold text-ink">
            {app.job.is_open ? (
              <Link to={`/jobs/${app.job.slug}`} className="hover:text-primary-strong">
                {app.job.title}
              </Link>
            ) : (
              app.job.title
            )}
          </h3>
          <p className="text-sm text-muted">
            {app.job.department} · {app.job.location} · Applied {formatDate(app.created_at)}
          </p>
          {app.reference && (
            <p className="mt-1 text-xs text-muted">
              Reference <span className="font-mono tabular-nums text-ink-soft">{app.reference}</span>
            </p>
          )}
        </div>
        <StatusBadge status={app.status} label={app.status_label} />
      </div>
      <Progress status={app.status} />
      <AssignmentNote app={app} />
      {app.onboarding && (
        <div className="mt-4 rounded-xl bg-success-soft px-4 py-3 text-sm text-success">
          <p>You accepted the offer. Upload your joining documents so HR can complete your onboarding.</p>
          <Link to="/candidate/onboarding" className="mt-2 inline-flex font-semibold underline">
            Upload joining documents
          </Link>
        </div>
      )}
      {app.can_withdraw && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {confirming ? (
            <>
              <span className="text-sm text-ink-soft">Withdraw this application?</span>
              <Button variant="danger" onClick={() => withdraw.mutate()} disabled={withdraw.isPending}>
                Yes, withdraw
              </Button>
              <Button variant="ghost" onClick={() => setConfirming(false)}>
                Keep it
              </Button>
            </>
          ) : (
            <Button variant="ghost" onClick={() => setConfirming(true)}>
              Withdraw
            </Button>
          )}
        </div>
      )}
      {withdraw.isError && <ErrorNote>Could not withdraw. Please try again.</ErrorNote>}
    </li>
  );
}

function Countdown({ until }: { until: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(id);
  }, []);
  const left = new Date(until).getTime() - now;
  if (left <= 0) return <>the window has closed</>;
  const h = Math.floor(left / 3_600_000);
  const m = Math.floor((left % 3_600_000) / 60_000);
  return (
    <>
      {h > 0 ? `${h} h ` : ''}
      {m} min left to start
    </>
  );
}

/** "Your next step": changes with the stage (assignment, interview slot, HR round, offer, documents). */
function NextStep({ apps }: { apps: CandidateApplication[] }) {
  const task = apps.find((a) => a.assignment && ['open', 'in_progress'].includes(a.assignment.state) && a.assignment.link);
  const offer = apps.find((a) => a.status === 'offer');
  const docs = apps.find((a) => a.onboarding);
  const hr = apps.find((a) => a.status === 'hr_round');
  const interview = apps.find((a) => a.status === 'technical');
  let body: { title: string; text: ReactNode; to: string; cta: string } | null = null;
  if (task?.assignment?.link) {
    body = {
      title: `Take your assignment for ${task.job.title}`,
      text: (
        <>
          It takes {task.assignment.duration_minutes} minutes once you start · <Countdown until={task.assignment.window_end} />.
        </>
      ),
      to: task.assignment.link,
      cta: task.assignment.state === 'in_progress' ? 'Continue the assignment' : 'Open the assignment',
    };
  } else if (offer) {
    body = {
      title: `Your offer for ${offer.job.title}`,
      text: 'Read the letter, then accept or decline it.',
      to: '#offers',
      cta: 'View the offer',
    };
  } else if (docs) {
    body = {
      title: 'Upload your joining documents',
      text: `HR reviews each one for ${docs.job.title}.`,
      to: '/candidate/onboarding',
      cta: 'Upload documents',
    };
  } else if (hr) {
    body = {
      title: `Prepare for your HR round: ${hr.job.title}`,
      text: 'Practise common HR questions with a mock interview.',
      to: '/practice',
      cta: 'Start a mock interview',
    };
  } else if (interview) {
    body = {
      title: `Pick your interview slot: ${interview.job.title}`,
      text: 'HIRA offered times that suit the panel.',
      to: '#interviews',
      cta: 'See your interview times',
    };
  }
  if (!body) return <TodayCard apps={apps} />;
  const internal = body.to.startsWith('#');
  return (
    <section
      aria-labelledby="next-step-heading"
      className="relative mb-6 overflow-hidden rounded-xl2 bg-midnight p-5 text-[#F2F0E9] shadow-lift sm:p-6"
    >
      <span aria-hidden="true" className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-lime/30 blur-3xl" />
      <p className="relative text-xs font-semibold uppercase tracking-[0.14em] text-lime">Your next step</p>
      <h2 id="next-step-heading" className="relative mt-1 font-display text-2xl font-semibold text-[#FFFFFF]">
        {body.title}
      </h2>
      <p className="relative mt-1 text-[#CFDDE5]">{body.text}</p>
      {internal ? (
        <a href={body.to} className={buttonClass('primary', 'relative mt-4')}>
          {body.cta} <Icon name="arrow" className="h-4 w-4" />
        </a>
      ) : (
        <Link to={body.to} className={buttonClass('primary', 'relative mt-4')}>
          {body.cta} <Icon name="arrow" className="h-4 w-4" />
        </Link>
      )}
    </section>
  );
}

function ProfileCompleteness() {
  const { user } = useAuth();
  const profile = useQuery({ queryKey: ['profile'], queryFn: () => api<ProfileData>('/profile'), retry: false });
  // Only a complete profile answer can be scored (an empty or failed one shows nothing rather than a wrong ring).
  if (!profile.data || !user || typeof profile.data.headline !== 'string' || !Array.isArray(profile.data.skills)) return null;
  const items = profileChecklist(profile.data, user.role);
  const done = items.filter((i) => i.done).length;
  const percent = Math.round((done / items.length) * 100);
  const missing = items.filter((i) => !i.done);
  return (
    <section aria-labelledby="completeness-heading" className="glass flex items-center gap-4 rounded-xl2 p-4">
      <CompletenessRing percent={percent} size={88} />
      <div className="min-w-0">
        <h2 id="completeness-heading" className="font-display text-lg font-semibold text-ink">
          Profile {percent}% complete
        </h2>
        <p className="text-sm text-ink-soft">
          {missing.length === 0 ? 'Everything is filled in.' : `Still to add: ${missing.map((m) => m.label.toLowerCase()).join(', ')}.`}
        </p>
        <Link to="/profile?welcome=1" className="mt-1 inline-block text-sm font-semibold text-primary-strong underline">
          Review your profile
        </Link>
      </div>
    </section>
  );
}

function ClosestJobs() {
  const map = useQuery({ queryKey: ['career-map'], queryFn: () => api<{ jobs: MapJob[] }>('/career/map'), retry: false });
  const jobs = map.data?.jobs.slice(0, 3) ?? [];
  return (
    <section aria-labelledby="closest-heading" className="glass rounded-xl2 p-4">
      <h2 id="closest-heading" className="font-display text-lg font-semibold text-ink">
        Jobs you&apos;re closest to
      </h2>
      {jobs.length ? (
        <ul className="mt-2 space-y-1 text-sm">
          {jobs.map((j) => (
            <li key={j.id} className="flex justify-between gap-2">
              <Link to={`/career/jobs/${j.id}`} className="text-ink hover:text-primary-strong hover:underline">
                {j.title}
              </Link>
              <span className="shrink-0 text-ink-soft">
                {j.band_label} ({j.score})
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-muted">Add your resume on the career map to see the jobs that fit you best.</p>
      )}
      <Link to="/career" className="mt-2 inline-block text-sm font-semibold text-primary-strong underline">
        Open your career map and shortlist
      </Link>
    </section>
  );
}

export function CandidateDashboard() {
  useDocumentTitle('My dashboard');
  const location = useLocation();
  const state = location.state as { flash?: string; welcome?: boolean } | null;
  const flash = state?.flash;
  const dashboard = useDashboard();
  const apps = useQuery({
    queryKey: ['my-applications'],
    queryFn: () => api<Paginated<CandidateApplication>>('/applications?page_size=50'),
  });
  const d = dashboard.data;

  return (
    <DashboardFrame
      title="My dashboard"
      actions={
        <Link to="/jobs" className={buttonClass('primary')}>
          Find more jobs
        </Link>
      }
    >
      {flash && (
        <div className="mb-4">
          <SuccessNote>{flash}</SuccessNote>
        </div>
      )}
      {state?.welcome && (
        <div className="mb-4">
          <SuccessNote>
            Welcome! We filled in your profile from your resume.{' '}
            <Link to="/profile?welcome=1" className="font-semibold underline">
              Review it now
            </Link>
            .
          </SuccessNote>
        </div>
      )}
      {d && <BriefingCard data={d} />}
      {apps.data && <NextStep apps={apps.data.results} />}
      {d && <KpiTiles kpis={d.kpis} />}
      {dashboard.isError && <ErrorNote onRetry={() => void dashboard.refetch()}>We could not load your numbers.</ErrorNote>}
      {d && <NeedsYou data={d} empty="Interview slots to pick, offers and documents appear here." />}
      <div className="mb-8 grid gap-4 md:grid-cols-2">
        <ProfileCompleteness />
        <ClosestJobs />
      </div>
      <div id="offers">
        <MyOffers />
      </div>
      <div id="interviews">
        <MyInterviews />
      </div>
      <section aria-labelledby="applications-heading" id="applications" className="mb-8">
        <h2 id="applications-heading" className="mb-3 font-display text-xl font-semibold text-ink">
          My applications
        </h2>
        {apps.isPending && <PageLoader />}
        {apps.isError && <ErrorNote onRetry={() => void apps.refetch()}>We could not load your applications.</ErrorNote>}
        {apps.data && apps.data.results.length === 0 && (
          <EmptyState title="You haven't applied yet">
            <Link to="/jobs" className="font-semibold text-primary-strong underline">
              Browse jobs
            </Link>{' '}
            and apply with your resume.
          </EmptyState>
        )}
        {apps.data && apps.data.results.length > 0 && (
          <ul className="flex flex-col gap-4">
            {apps.data.results.map((app) => (
              <ApplicationRow key={app.id} app={app} />
            ))}
          </ul>
        )}
      </section>
      <QuickActions items={QUICK} />
      {d && <RecentActivity items={d.recent} title="Notifications" />}
    </DashboardFrame>
  );
}
