import { lazy, Suspense, useState, type FormEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { HeroClimb, HowItWorks, StepStrip } from '@/components/HeroClimb';
import { FeaturedRole, LogoIntro, MarqueeDivider, SkillChips, Ticker } from '@/components/HomeMotion';
import { JobCard } from '@/components/JobCard';
import { DepartmentStrips } from '@/components/JobsSections';
import { usePublicStats } from '@/lib/jobsData';
import { Icon } from '@/components/Icon';
import { Reveal } from '@/components/motion';
import { buttonClass, Button, ErrorNote } from '@/components/ui';
import { STORY_SECONDS, openStory } from '@/lib/story';
import { VISITOR_TOUR_EVENT } from '@/lib/tours';
import { api } from '@/lib/api';
import { assistant, brand } from '@/lib/brand';
import type { IconName } from '@/lib/nav';
import { useSeo } from '@/lib/hooks';
import type { Department, Paginated, PublicJob } from '@/lib/types';
import journey from '@/data/hiring-journey.json';
import type { BookPage } from '@/components/FlipBook';

// The flip-book is below the fold: its code loads only when the home page renders it.
const FlipBook = lazy(() => import('@/components/FlipBook').then((m) => ({ default: m.FlipBook })));

const JOURNEY_PAGES: BookPage[] = journey.chapters.map((c, i) => ({
  key: c.step,
  kicker: `Chapter ${i + 1}`,
  heading: c.step,
  sections: [
    { title: 'What happens', body: c.what },
    { title: 'What HIRA does', body: c.hira },
    { title: 'Tip', body: c.tip },
  ],
}));

const SEO = {
  title: `${brand.name} · ${brand.tagline}`,
  description: `Find open roles at ${brand.employerName}, apply in minutes with your resume and follow every step from application to your first day.`,
};

/** The glass feature bar at the bottom of the hero; each links to its part of /for-recruiters. */
const FEATURES: { label: string; text: string; icon: IconName; to: string }[] = [
  { label: 'Explainable matching', text: 'Every score comes with its reasons.', icon: 'chart', to: '/for-recruiters#matching' },
  { label: 'Fair screening', text: 'Blind review, no photo or surname.', icon: 'scale', to: '/for-recruiters#fair-screening' },
  { label: `${assistant.name} assistant`, text: 'Guides every role, people decide.', icon: 'sparkle', to: '/for-recruiters#hira' },
  { label: 'Hire to payroll', text: 'One flow to the first payslip.', icon: 'layers', to: '/for-recruiters#overview' },
];

function FeatureBar() {
  return (
    <nav aria-label="What makes it different" className="glass-strong rounded-xl2 p-2 sm:p-3">
      <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-4">
        {FEATURES.map((f) => (
          <li key={f.label}>
            <Link to={f.to} className="lift flex items-center gap-3 rounded-xl p-2.5 hover:bg-white/40 focus-visible:bg-white/40">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-midnight text-lime shadow-card" aria-hidden="true">
                <Icon name={f.icon} className="h-5 w-5" />
              </span>
              <span className="min-w-0">
                <span className="block font-display text-sm font-semibold text-ink">{f.label}</span>
                <span className="block text-xs text-ink-soft">{f.text}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function HomePage() {
  useSeo(SEO);
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const latest = useQuery({
    queryKey: ['public-jobs', 'latest'],
    queryFn: () => api<Paginated<PublicJob>>('/public/jobs?page_size=6'),
  });
  const departments = useQuery({ queryKey: ['departments'], queryFn: () => api<Department[]>('/departments') });
  const stats = usePublicStats();
  const [featured, setFeatured] = useState(0);
  const [paused, setPaused] = useState(false);
  const jobs = latest.data?.results ?? [];
  const featuredJob = jobs.length ? jobs[featured % jobs.length] : null;

  const onSearch = (event: FormEvent) => {
    event.preventDefault();
    navigate(q.trim() ? `/jobs?q=${encodeURIComponent(q.trim())}` : '/jobs');
  };

  return (
    <div className={paused ? 'motion-paused' : undefined}>
      <LogoIntro />
      <HeroClimb
        features={<FeatureBar />}
        after={<StepStrip />}
        overlay={(compact) => <SkillChips job={featuredJob} compact={compact} />}
        featured={jobs.length > 0 ? <FeaturedRole jobs={jobs} index={featured} onChange={setFeatured} /> : undefined}
        search={
          <>
            {/* The job search sits on a glass card. */}
        <div className="glass-strong max-w-xl rounded-xl2 p-3 sm:p-4" data-tour="home-search">
          <form role="search" onSubmit={onSearch} className="flex flex-col gap-2 sm:flex-row">
            <label htmlFor="home-search" className="sr-only">
              Search jobs by title or keyword
            </label>
            <input
              id="home-search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Try “React”, “Data” or “Sales”"
              className="field-glass min-h-12 flex-1 rounded-xl border px-4 text-ink placeholder:text-muted focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30"
            />
            <Button type="submit" className="min-h-12">
              <Icon name="search" /> Search jobs
            </Button>
          </form>
          {departments.data && departments.data.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-2" aria-label="Browse by department">
              {departments.data.map((d) => (
                <li key={d.slug}>
                  <Link
                    to={`/jobs?department=${d.slug}`}
                    className="glass-pill inline-flex min-h-9 items-center rounded-full px-3 text-sm font-medium text-ink-soft hover:border-primary hover:text-ink"
                  >
                    {d.name}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
          </>
        }
      >
        <p className="glass-pill inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold text-ink">
          <span className="h-2 w-2 rounded-full bg-lime ring-2 ring-midnight/30" aria-hidden="true" />
          Careers at {brand.employerName}
        </p>
        <h1 id="hero-heading" className="mt-4 font-display text-4xl font-bold leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-6xl">
          Climb to your <span className="lime-mark">career peak</span>.
        </h1>
        <p className="mt-4 max-w-xl text-lg text-ink-soft">
          From your first application to your first payslip, every step is clear, fair and guided by {assistant.name}.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link to="/jobs" className={buttonClass('primary', 'min-h-12 px-5 text-base')}>
            Explore jobs <Icon name="arrow" className="h-4 w-4" />
          </Link>
          <a href="#how-it-works" className={buttonClass('secondary', 'min-h-12 px-5 text-base')}>
            See how it works
          </a>
          {/* UI Part 3: the 60 second story film (full screen) and HIRA's visitor tour. */}
          <button type="button" data-tour="watch-story" onClick={openStory} className={buttonClass('secondary', 'min-h-12 px-4 text-base')}>
            <Icon name="play" className="h-4 w-4" /> Watch the story ({STORY_SECONDS} s)
          </button>
        </div>
        <p className="mt-3 text-sm">
          <button
            type="button"
            onClick={() => window.dispatchEvent(new Event(VISITOR_TOUR_EVENT))}
            className="font-semibold text-primary-strong underline"
          >
            Take a quick tour with {assistant.name}
          </button>
        </p>
      </HeroClimb>

      <div className="mx-auto w-full max-w-6xl px-4 pb-12 sm:px-6">
        {stats.data && (
          <div className="mt-6">
            <Ticker stats={stats.data} paused={paused} onPause={setPaused} />
          </div>
        )}
        <section id="how-it-works" className="mt-14 scroll-mt-28" aria-labelledby="how-heading">
          <h2 id="how-heading" className="font-display text-2xl font-semibold text-ink sm:text-3xl">
            How it works
          </h2>
          <p className="mt-1 max-w-2xl text-ink-soft">
            Eight clear steps, the same for everyone. {assistant.name} explains each one; people make the decisions.
          </p>
          <div className="mt-6">
            <HowItWorks />
          </div>
        </section>

        <MarqueeDivider />

        <section aria-labelledby="journey-heading">
          <h2 id="journey-heading" className="font-display text-2xl font-semibold text-ink sm:text-3xl">
            {journey.title}
          </h2>
          <p className="mb-6 mt-1 max-w-2xl text-ink-soft">{journey.intro}</p>
          <div className="mx-auto max-w-2xl">
            <Suspense fallback={<div className="book-page skeleton min-h-[26rem]" aria-hidden="true" />}>
              <FlipBook label={journey.title} pages={JOURNEY_PAGES} />
            </Suspense>
          </div>
        </section>

        <MarqueeDivider reverse />

        <section aria-labelledby="latest-heading">
        <div className="mb-4 flex items-end justify-between gap-4">
          <h2 id="latest-heading" className="font-display text-2xl font-semibold text-ink">
            Latest roles
          </h2>
          <Link to="/jobs" className={buttonClass('secondary')}>
            All jobs <Icon name="arrow" className="h-4 w-4" />
          </Link>
        </div>
        {latest.isPending && <p className="text-muted">Loading roles…</p>}
        {latest.isError && <ErrorNote onRetry={() => void latest.refetch()}>We could not load the latest roles.</ErrorNote>}
        {latest.data && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {latest.data.results.map((job, i) => (
              <Reveal key={job.slug} index={i}>
                <JobCard job={job} headingLevel="h3" />
              </Reveal>
            ))}
          </div>
        )}
      </section>

      <DepartmentStrips />
      </div>
    </div>
  );
}
