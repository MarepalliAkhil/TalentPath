import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { TodayCard } from '@/components/RoleSections';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, StatusBadge, SuccessNote, buttonClass } from '@/components/ui';
import { api } from '@/lib/api';
import { firstName, formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { CandidateApplication, Paginated } from '@/lib/types';
import { MyInterviews, MyOffers } from './CandidateHiring';

/** Candidate-safe step names: no internal stages such as "Selected" (Prompt 2). */
const STEPS: { key: string; label: string; stages: string[] }[] = [
  { key: 'applied', label: 'Applied', stages: ['applied'] },
  { key: 'review', label: 'Review', stages: ['shortlisted'] },
  { key: 'assignment', label: 'Assignment', stages: ['assignment'] },
  { key: 'interview', label: 'Interview', stages: ['technical', 'selected'] },
  { key: 'hr', label: 'HR round', stages: ['hr_round'] },
  { key: 'offer', label: 'Offer', stages: ['offer'] },
  { key: 'joining', label: 'Joining', stages: ['onboarding', 'hired'] },
];

function Progress({ status }: { status: string }) {
  const index = STEPS.findIndex((s) => s.stages.includes(status));
  if (index < 0) return null;
  return (
    <ol className="mt-4 grid grid-cols-7 gap-1" aria-label="Application progress">
      {STEPS.map((step, i) => (
        <li key={step.key} className="flex flex-col gap-1">
          <span className={`h-1.5 rounded-full ${i <= index ? 'bg-lime ring-1 ring-midnight/20' : 'bg-ink/10'}`} aria-hidden="true" />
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
    <li className="glass rounded-xl2 p-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="font-display text-lg font-semibold text-ink">
            {app.job.is_open ? (
              <Link to={`/jobs/${app.job.slug}`} className="hover:text-primary-strong">
                {app.job.title}
              </Link>
            ) : (
              app.job.title
            )}
          </h2>
          <p className="text-sm text-muted">
            {app.job.department} · {app.job.location} · Applied {formatDate(app.created_at)}
          </p>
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

export function CandidateDashboard() {
  useDocumentTitle('My applications');
  const { user } = useAuth();
  const location = useLocation();
  const flash = (location.state as { flash?: string } | null)?.flash;
  const apps = useQuery({
    queryKey: ['my-applications'],
    queryFn: () => api<Paginated<CandidateApplication>>('/applications?page_size=50'),
  });

  return (
    <>
      <PageHeader
        title="My applications"
        intro={user ? `Hi ${firstName(user.full_name)}, here is where every application stands.` : undefined}
        actions={
          <Link to="/jobs" className={buttonClass('primary')}>
            Find more jobs
          </Link>
        }
      />
      {flash && (
        <div className="mb-4">
          <SuccessNote>{flash}</SuccessNote>
        </div>
      )}
      {apps.data && <TodayCard apps={apps.data.results} />}
      <MyOffers />
      <MyInterviews />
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
    </>
  );
}
