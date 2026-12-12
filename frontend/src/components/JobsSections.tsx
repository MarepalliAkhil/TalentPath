import { useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { useStill } from '@/lib/appearance';
import { useMediaQuery } from '@/lib/hooks';
import { departmentVisual } from '@/lib/departments';
import { departmentSources } from '@/lib/images';
import { PATH_CATEGORIES, useLatestJobs, usePublicStats, type PathCategory } from '@/lib/jobsData';
import { FanStack } from './FanStack';
import { Icon } from './Icon';
import { ShortlistToggle } from './Shortlist';

/* The jobs page's interactive sections (UI Part 2): "Find your path", "Top roles this week" and
   "Find your team". Every number comes from the API; nothing here changes data. */

/** A horizontal, snap-scrolling carousel of categories with previous and next buttons. */
export function PathCarousel({ active, onPick }: { active?: string; onPick: (category: PathCategory) => void }) {
  const track = useRef<HTMLUListElement>(null);
  const still = useStill();
  const scroll = (dir: number) => {
    const el = track.current;
    if (!el) return;
    el.scrollBy({ left: dir * Math.max(200, el.clientWidth * 0.7), behavior: still ? 'auto' : 'smooth' });
  };
  return (
    <section aria-labelledby="path-heading" className="mt-8">
      <div className="mb-3 flex items-end justify-between gap-3">
        <div>
          <h2 id="path-heading" className="font-display text-xl font-semibold text-ink">
            Find your path
          </h2>
          <p className="text-sm text-ink-soft">One tap applies the matching filters.</p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            className="icon-btn press flex h-10 w-10 items-center justify-center rounded-full"
            onClick={() => scroll(-1)}
            aria-label="Scroll categories left"
          >
            <Icon name="chevronLeft" />
          </button>
          <button
            type="button"
            className="icon-btn press flex h-10 w-10 items-center justify-center rounded-full"
            onClick={() => scroll(1)}
            aria-label="Scroll categories right"
          >
            <Icon name="chevronRight" />
          </button>
        </div>
      </div>
      <ul ref={track} className="hero-steps -mx-1 flex snap-x snap-mandatory gap-3 overflow-x-auto px-1 pb-2" aria-label="Job categories">
        {PATH_CATEGORIES.map((c) => {
          const on = active === c.key;
          return (
            <li key={c.key} className="w-44 shrink-0 snap-start sm:w-52">
              <button
                type="button"
                aria-pressed={on}
                onClick={() => onPick(c)}
                className={`lift press flex h-full w-full flex-col items-start gap-2 rounded-xl2 p-4 text-left ${on ? 'border-2 border-midnight/60 bg-lime text-midnight shadow-glow-lime' : 'glass'}`}
              >
                <span
                  className={`flex h-10 w-10 items-center justify-center rounded-xl ${on ? 'bg-midnight text-lime' : 'bg-midnight text-lime shadow-card'}`}
                  aria-hidden="true"
                >
                  <Icon name={c.icon} className="h-5 w-5" />
                </span>
                <span className={`font-display font-semibold ${on ? 'text-midnight' : 'text-ink'}`}>{c.label}</span>
                <span className={`text-xs ${on ? 'text-midnight' : 'text-ink-soft'}`}>{c.text}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** "Top roles this week": the six newest open roles as a fanned stack numbered 01 to 06. */
export function TopRoles() {
  const latest = useLatestJobs();
  const jobs = latest.data?.results ?? [];
  if (jobs.length === 0) return null;
  return (
    <section aria-labelledby="top-roles-heading" className="mt-10">
      <h2 id="top-roles-heading" className="font-display text-xl font-semibold text-ink">
        Top roles this week
      </h2>
      <p className="mb-4 text-sm text-ink-soft">The newest openings. Swipe or use the arrows to flip through them.</p>
      <FanStack
        items={jobs}
        label="Top roles this week"
        itemLabel="role"
        getKey={(j) => j.slug}
        renderCard={(job, i) => (
          <article className="glass-strong flex h-full flex-col rounded-xl2 p-5 shadow-lift">
            <div className="flex items-start justify-between gap-3">
              <span className="font-display text-4xl font-bold leading-none text-ink/25" aria-hidden="true">
                {String(i + 1).padStart(2, '0')}
              </span>
              <ShortlistToggle job={job} />
            </div>
            <h3 className="mt-3 font-display text-xl font-semibold text-ink">
              <Link to={`/jobs/${job.slug}`} className="hover:underline">
                {job.title}
              </Link>
            </h3>
            <p className="text-sm font-medium text-ink-soft">{job.company?.name ?? job.department.name}</p>
            <p className="mt-2 text-sm text-ink-soft">
              {job.location.name} · {job.work_mode_label}
              {job.ctc ? ` · ${job.ctc.label}` : ''}
            </p>
            <ul className="mt-auto flex flex-wrap gap-1.5 pt-3" aria-label="Key skills">
              {job.required_skills.slice(0, 4).map((s) => (
                <li key={s.slug} className="glass-pill rounded-full px-2.5 py-0.5 text-xs font-medium text-ink">
                  {s.name}
                </li>
              ))}
            </ul>
          </article>
        )}
      />
    </section>
  );
}

function Strip({
  name,
  slug,
  count,
  open,
  onOpen,
  compact,
}: {
  name: string;
  slug: string;
  count: number;
  open: boolean;
  onOpen: () => void;
  compact: boolean;
}) {
  const [missing, setMissing] = useState(false);
  const still = useStill();
  const visual = departmentVisual(slug);
  const photo = departmentSources(slug);
  const showPhoto = photo !== null && !missing;
  const roles = `${count} open ${count === 1 ? 'role' : 'roles'}`;
  const expanded = open || compact;
  return (
    <motion.li
      layout={!still && !compact}
      transition={{ type: 'spring', stiffness: 220, damping: 28 }}
      className={compact ? '' : 'min-w-0'}
      style={compact ? undefined : { flex: open ? '3 1 0%' : '1 1 0%' }}
      onMouseEnter={onOpen}
    >
      <Link
        to={`/jobs?department=${slug}`}
        onFocus={onOpen}
        data-department={slug}
        className={`group relative block overflow-hidden rounded-xl2 border border-white/60 shadow-glass ${compact ? 'h-28' : 'h-[22rem]'}`}
        style={{ backgroundImage: visual.gradient }}
      >
        {showPhoto && (
          <img
            src={photo.src}
            srcSet={photo.srcSet}
            sizes={compact ? '92vw' : '(min-width: 1024px) 40vw, 60vw'}
            alt=""
            loading="lazy"
            decoding="async"
            onError={() => setMissing(true)}
            className="absolute inset-0 h-full w-full object-cover object-[50%_62%] transition-transform duration-700 group-hover:scale-105"
          />
        )}
        {!showPhoto && (
          <span aria-hidden="true" className="absolute right-4 top-4 text-[#FFFFFF]/30">
            <Icon name={visual.icon} className={compact ? 'h-14 w-14' : 'h-24 w-24'} />
          </span>
        )}
        {/* Scrim so the white label stays readable on any photo. */}
        <span aria-hidden="true" className="absolute inset-0 bg-gradient-to-t from-[#061824]/85 via-[#061824]/25 to-transparent" />
        {expanded ? (
          <span className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 p-4">
            <span className="min-w-0">
              <span className="flex items-center gap-2 font-display font-semibold text-[#FFFFFF]">
                <Icon name={visual.icon} className="h-5 w-5 shrink-0" />
                {/* The link's name comes from its visible words ("Finance", "1 open role"), so it always matches
                    what is on screen (axe label-content-name-mismatch); the hidden colon joins them. */}
                <span className={compact ? 'text-lg' : 'text-2xl'}>
                  {name}
                  <span className="sr-only">:</span>
                </span>
              </span>
              <motion.span
                initial={still ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="mt-1 inline-flex items-center gap-2 rounded-full bg-lime px-2.5 py-0.5 text-sm font-semibold text-midnight"
              >
                {roles}
              </motion.span>
            </span>
            <span
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[#FFFFFF]/90 text-midnight"
              aria-hidden="true"
            >
              <Icon name="arrow" className="h-4 w-4" />
            </span>
          </span>
        ) : (
          /* Collapsed: the icon on top and the whole name written bottom to top, so nothing is cut off. */
          <span className="absolute inset-0 flex flex-col items-center justify-between gap-2 px-2 py-4 text-[#FFFFFF]">
            <Icon name={visual.icon} className="h-6 w-6 shrink-0" />
            <span
              className="font-display text-base font-semibold leading-tight [text-orientation:mixed] [writing-mode:vertical-rl] rotate-180 whitespace-nowrap"
              data-testid="strip-vertical-name"
            >
              {name}
              <span className="sr-only">: {roles}</span>
            </span>
          </span>
        )}
      </Link>
    </motion.li>
  );
}

/**
 * "Find your team": tall glass-framed department photos; the one under the pointer (or focused, or tapped)
 * widens to show its open roles. A stacked list on phones. The width change runs through framer-motion's
 * layout animation, which moves the strips with transforms.
 */
export function DepartmentStrips({ headingLevel = 'h2' }: { headingLevel?: 'h2' | 'h3' }) {
  const stats = usePublicStats();
  const compact = !useMediaQuery('(min-width: 768px)');
  const [open, setOpen] = useState(0);
  const depts = stats.data?.departments ?? [];
  if (depts.length === 0) return null;
  const Heading = headingLevel;
  return (
    <section aria-labelledby="teams-heading" className="mt-12">
      <Heading id="teams-heading" className="font-display text-2xl font-semibold text-ink">
        Find your team
      </Heading>
      <p className="mb-4 text-sm text-ink-soft">Open roles in each department right now.</p>
      <ul className={compact ? 'flex flex-col gap-3' : 'flex gap-3'}>
        {depts.map((d, i) => (
          <Strip
            key={d.slug}
            name={d.name}
            slug={d.slug}
            count={d.open_roles}
            open={open === i}
            onOpen={() => setOpen(i)}
            compact={compact}
          />
        ))}
      </ul>
    </section>
  );
}
