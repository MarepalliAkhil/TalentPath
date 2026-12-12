import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { assistant } from '@/lib/brand';
import { formatDate } from '@/lib/format';
import type { PublicJob } from '@/lib/types';
import { Icon } from './Icon';
import { ShortlistToggle } from './Shortlist';
import { buttonClass, Chip } from './ui';

/** Up to two initials of the company (or the department) for the card's badge. */
function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('');
}

export function JobCard({
  job,
  headingLevel = 'h2',
  shortlist = true,
  actions = false,
}: {
  job: PublicJob;
  headingLevel?: 'h2' | 'h3';
  /** The + button that adds the job to "Your shortlist" (UI Part 2). */
  shortlist?: boolean;
  /** Apply and Apply with HIRA buttons on the card (the jobs page; hidden for signed-in staff, who cannot apply). */
  actions?: boolean;
}) {
  const { user } = useAuth();
  const Heading = headingLevel;
  const badge = initials(job.company?.name ?? job.department.name);
  return (
    <article className="glass lift group relative h-full rounded-xl2 p-5 focus-within:ring-2 focus-within:ring-primary">
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#0B3048] to-[#0E5270] font-display text-sm font-bold text-snow shadow-card ring-2 ring-lime/70"
        >
          {badge}
        </span>
        <div className="flex min-w-0 flex-wrap items-center gap-2 pt-0.5 text-xs font-semibold uppercase tracking-wide text-primary-strong">
          <span>{job.department.name}</span>
          <span aria-hidden="true">·</span>
          <span>{job.level}</span>
        </div>
        {shortlist && (
          <div className="-mr-1 -mt-1 ml-auto">
            <ShortlistToggle job={job} />
          </div>
        )}
      </div>
      <Heading className="mt-2 font-display text-lg font-semibold text-ink">
        <Link to={`/jobs/${job.slug}`} className="after:absolute after:inset-0 after:rounded-xl2 focus:outline-none">
          {job.title}
        </Link>
      </Heading>
      {job.company && <p className="mt-1 text-sm font-medium text-ink-soft">{job.company.name}</p>}
      <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
        <span className="inline-flex items-center gap-1">
          <Icon name="pin" className="h-4 w-4" />
          {job.location.name}
        </span>
        <span>{job.work_mode_label}</span>
        {job.ctc && <span>{job.ctc.label}</span>}
        {job.published_at && (
          <span className="inline-flex items-center gap-1">
            <Icon name="clock" className="h-4 w-4" />
            Posted {formatDate(job.published_at)}
          </span>
        )}
      </p>
      <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Key skills">
        {job.required_skills.slice(0, 4).map((s) => (
          <li key={s.slug}>
            <Chip>{s.name}</Chip>
          </li>
        ))}
      </ul>
      {actions && (!user || user.role === 'candidate') && (
        <div className="relative z-10 mt-4 flex flex-wrap gap-2">
          <Link to={`/jobs/${job.slug}/apply`} className={buttonClass('primary', 'min-h-10 px-4')}>
            Apply<span className="sr-only"> to {job.title}</span>
          </Link>
          <Link to={`/jobs/${job.slug}/apply-chat`} className={buttonClass('secondary', 'min-h-10 px-4')}>
            Apply with {assistant.name}
            <span className="sr-only"> to {job.title}</span>
          </Link>
        </div>
      )}
    </article>
  );
}
