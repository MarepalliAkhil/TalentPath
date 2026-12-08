import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { useStill } from '@/lib/appearance';
import { brand } from '@/lib/brand';
import type { PublicJob, PublicStats, SkillRef } from '@/lib/types';
import { Icon, type AnyIcon } from './Icon';

/*
 * The home page's signature motion (UI Part 2, docs/DESIGN.md "Motion catalogue"): the logo intro, skill
 * chips around the mountain, the featured role switcher, the live ticker and the outlined marquee
 * dividers. Transform and opacity only; every piece has a still version for "Reduce motion".
 */

// ------------------------------------------------------------------------------------------ logo intro
export const INTRO_FLAG = 'tp-intro-seen';
const INTRO_MS = 2300;

function introWanted(still: boolean) {
  if (still || import.meta.env.MODE === 'test') return false;
  try {
    return window.sessionStorage.getItem(INTRO_FLAG) !== '1';
  } catch {
    return false;
  }
}

/**
 * Once per browser session: the logo draws in on a midnight curtain, HIRA's lime sparkle pops, then the
 * curtain lifts (2.3 s at most). Click anywhere or press Escape to skip. The page loads behind it, and it
 * is hidden from screen readers (they go straight to the page). End-to-end tests set the session flag.
 */
export function LogoIntro() {
  const still = useStill();
  const [show, setShow] = useState(() => introWanted(still));
  const done = useCallback(() => setShow(false), []);
  useEffect(() => {
    if (!show) return;
    try {
      window.sessionStorage.setItem(INTRO_FLAG, '1');
    } catch {
      // no session storage: the intro may play again on the next visit
    }
    const timer = window.setTimeout(done, INTRO_MS);
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && done();
    document.addEventListener('keydown', onKey);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('keydown', onKey);
    };
  }, [show, done]);
  const logo = typeof __BRAND_LOGO__ === 'string' ? __BRAND_LOGO__ : '';
  return (
    <AnimatePresence>
      {show && (
        <motion.div
          aria-hidden="true"
          data-testid="logo-intro"
          className="intro-curtain fixed inset-0 z-[80] flex cursor-pointer flex-col items-center justify-center"
          onClick={done}
          initial={{ opacity: 1 }}
          exit={{ opacity: 0, y: '-4%' }}
          transition={{ duration: 0.45, ease: 'easeInOut' }}
        >
          <div className="relative flex items-center gap-4">
            {logo ? (
              <motion.img
                src={logo}
                alt=""
                className="h-16 w-auto"
                initial={{ opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.6 }}
              />
            ) : (
              <svg viewBox="0 0 32 32" className="h-16 w-16 sm:h-20 sm:w-20">
                <motion.rect
                  width="32"
                  height="32"
                  rx="7"
                  fill="#B9F12F"
                  initial={{ scale: 0.4, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  transition={{ duration: 0.45, ease: 'backOut' }}
                  style={{ transformOrigin: '16px 16px' }}
                />
                <motion.path
                  d="M8 21c4.5 0 5.5-10 10-10s3.5 6 6 6"
                  fill="none"
                  stroke="#0B3048"
                  strokeWidth="3"
                  strokeLinecap="round"
                  initial={{ pathLength: 0 }}
                  animate={{ pathLength: 1 }}
                  transition={{ delay: 0.35, duration: 0.8, ease: 'easeInOut' }}
                />
              </svg>
            )}
            <motion.span
              className="font-display text-4xl font-bold tracking-tight text-[#F2F0E9] sm:text-5xl"
              initial={{ opacity: 0, x: -12 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.55, duration: 0.5 }}
            >
              {brand.name}
            </motion.span>
            <motion.svg
              viewBox="0 0 24 24"
              className="absolute -right-8 -top-6 h-8 w-8 text-lime drop-shadow-[0_0_10px_rgb(185_241_47/0.9)]"
              initial={{ scale: 0, rotate: -30, opacity: 0 }}
              animate={{ scale: [0, 1.25, 1], rotate: 45, opacity: 1 }}
              transition={{ delay: 1.2, duration: 0.6 }}
            >
              <path d="M12 2l2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z" fill="currentColor" />
            </motion.svg>
          </div>
          <motion.p
            className="mt-6 text-sm text-[#CFDDE5]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.9, duration: 0.4 }}
          >
            {brand.tagline} · click or press Esc to skip
          </motion.p>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

// ------------------------------------------------------------------------------------------ skill chips
function iconFor(skill: string): AnyIcon {
  const s = skill.toLowerCase();
  if (/(sql|data|excel|analytic|power ?bi|tableau|statistic|pandas)/.test(s)) return 'chart';
  if (/(communicat|english|present|negotiat|stakeholder|writing|customer)/.test(s)) return 'chat';
  if (/(design|figma|ux|ui|illustrat)/.test(s)) return 'layers';
  if (/(recruit|hr|people|payroll|labour|labor)/.test(s)) return 'users';
  if (/(sales|crm|lead)/.test(s)) return 'compass';
  return 'code';
}

/** Where chips sit around the mountain (percent of its box); left ones anchor left, right ones right. */
const SLOTS = [
  { x: 1, y: 22, side: 'left' as const, to: { x: 34, y: 40 } },
  { x: 92, y: 30, side: 'right' as const, to: { x: 66, y: 44 } },
  { x: 0, y: 52, side: 'left' as const, to: { x: 30, y: 58 } },
  { x: 95, y: 60, side: 'right' as const, to: { x: 70, y: 60 } },
  { x: 6, y: 80, side: 'left' as const, to: { x: 36, y: 74 } },
  { x: 90, y: 84, side: 'right' as const, to: { x: 64, y: 76 } },
];

/**
 * The featured role's skills as glass pills around the mountain, each with a thin dashed pointer and a
 * small tag. They fly out from the mountain when the role changes and bob gently (a CSS float).
 */
export function SkillChips({ job, compact }: { job: PublicJob | null; compact: boolean }) {
  const still = useStill();
  if (!job) return null;
  const chips: { skill: SkillRef; tag: string }[] = [
    ...job.required_skills.map((skill) => ({ skill, tag: 'Required' })),
    ...job.nice_to_have_skills.map((skill) => ({ skill, tag: 'Bonus' })),
  ].slice(0, compact ? 4 : SLOTS.length);
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[15]">
      {!compact && (
        <svg className="absolute inset-0 h-full w-full" viewBox="0 0 100 100" preserveAspectRatio="none">
          {chips.map((c, i) => {
            const slot = SLOTS[i];
            const fromX = slot.side === 'left' ? slot.x + 14 : slot.x - 14;
            return (
              <motion.line
                key={`${job.slug}-${c.skill.slug}`}
                className="chip-pointer"
                vectorEffect="non-scaling-stroke"
                x1={fromX}
                y1={slot.y}
                x2={slot.to.x}
                y2={slot.to.y}
                initial={still ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ delay: 0.25 + i * 0.06 }}
              />
            );
          })}
        </svg>
      )}
      <AnimatePresence>
        {chips.map((c, i) => {
          const slot = SLOTS[i];
          const anchor = slot.side === 'left' ? { left: `${slot.x}%` } : { right: `${100 - slot.x}%` };
          return (
            <motion.div
              key={`${job.slug}-${c.skill.slug}`}
              className="absolute -translate-y-1/2"
              style={{ ...anchor, top: `${slot.y}%` }}
              initial={false}
              exit={{ opacity: 0, transition: { duration: still ? 0 : 0.2 } }}
            >
              <motion.div
                initial={still ? false : { opacity: 0, scale: 0.6, x: slot.side === 'left' ? 60 : -60 }}
                animate={{ opacity: 1, scale: 1, x: 0 }}
                transition={{ type: 'spring', stiffness: 220, damping: 20, delay: still ? 0 : i * 0.07 }}
              >
                <span
                  className={`skill-chip ${still ? '' : 'animate-float'} ${compact ? 'px-2 py-0.5 text-[11px]' : ''}`}
                  style={{ animationDelay: `${i * 0.6}s` }}
                >
                  <Icon name={iconFor(c.skill.name)} className="h-3.5 w-3.5 text-primary-strong" />
                  {c.skill.name}
                  {!compact && (
                    <span className="rounded-full bg-midnight px-1.5 py-px text-[10px] font-bold uppercase tracking-wide text-lime">
                      {c.tag}
                    </span>
                  )}
                </span>
              </motion.div>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ featured role
const ADVANCE_MS = 6000;

/**
 * A real open job at a time (the six newest), with dots and previous and next. Advances every 6 s; pauses
 * on hover, on focus, while the tab is hidden, when paused with the button, and always with "Reduce
 * motion". While it advances on its own the slide is not announced; after a person moves it, it is
 * (polite), following the WAI carousel pattern.
 */
export function FeaturedRole({
  jobs,
  index,
  onChange,
  interval = ADVANCE_MS,
}: {
  jobs: PublicJob[];
  index: number;
  onChange: (index: number) => void;
  /** Milliseconds between slides (tests use a short one). */
  interval?: number;
}) {
  const still = useStill();
  const [paused, setPaused] = useState(false);
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const [hidden, setHidden] = useState(() => typeof document !== 'undefined' && document.hidden);
  const [userMoved, setUserMoved] = useState(false);
  const n = jobs.length;
  const running = n > 1 && !still && !paused && !hover && !focus && !hidden;

  useEffect(() => {
    const onVis = () => setHidden(document.hidden);
    document.addEventListener('visibilitychange', onVis);
    return () => document.removeEventListener('visibilitychange', onVis);
  }, []);
  const latest = useRef({ index, onChange, n });
  latest.current = { index, onChange, n };
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      const { index: i, onChange: change, n: count } = latest.current;
      change((i + 1) % count);
    }, interval);
    return () => window.clearInterval(timer);
  }, [running, interval]);

  if (n === 0) return null;
  const job = jobs[index % n];
  const move = (to: number) => {
    setUserMoved(true);
    onChange((to + n) % n);
  };
  return (
    <section
      aria-roledescription="carousel"
      aria-label="Featured roles"
      className="glass-strong relative z-20 rounded-xl2 p-4 shadow-lift"
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setFocus(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setFocus(false)}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-primary-strong">Featured role</p>
        <div className="flex items-center gap-1">
          {n > 1 && !still && (
            <button
              type="button"
              className="flex h-9 w-9 items-center justify-center rounded-full text-ink-soft hover:bg-ink/5"
              onClick={() => setPaused((p) => !p)}
              aria-label={paused ? 'Play the featured roles' : 'Pause the featured roles'}
            >
              <Icon name={paused ? 'play' : 'pause'} className="h-4 w-4" />
            </button>
          )}
          <button
            type="button"
            className="flex h-9 w-9 items-center justify-center rounded-full text-ink-soft hover:bg-ink/5"
            onClick={() => move(index - 1)}
            aria-label="Previous featured role"
          >
            <Icon name="chevronLeft" className="h-4 w-4" />
          </button>
          <button
            type="button"
            className="flex h-9 w-9 items-center justify-center rounded-full text-ink-soft hover:bg-ink/5"
            onClick={() => move(index + 1)}
            aria-label="Next featured role"
          >
            <Icon name="chevronRight" className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div aria-live={userMoved && !running ? 'polite' : 'off'} aria-atomic="true" className="relative min-h-[5.5rem]">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={job.slug}
            role="group"
            aria-roledescription="slide"
            aria-label={`${(index % n) + 1} of ${n}`}
            initial={still ? false : { opacity: 0, x: 16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={still ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, x: -16 }}
            transition={{ duration: 0.25, ease: 'easeOut' }}
          >
            <h2 className="mt-1 font-display text-lg font-semibold text-ink">
              <Link to={`/jobs/${job.slug}`} className="hover:underline">
                {job.title}
              </Link>
            </h2>
            <p className="text-sm font-medium text-ink-soft">{job.company?.name ?? job.department.name}</p>
            <p className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-sm text-ink-soft">
              <span className="inline-flex items-center gap-1">
                <Icon name="pin" className="h-4 w-4" />
                {job.location.name}
              </span>
              <span>{job.work_mode_label}</span>
              {job.ctc && <span className="font-semibold text-ink">{job.ctc.label}</span>}
            </p>
          </motion.div>
        </AnimatePresence>
      </div>
      {n > 1 && (
        <div className="mt-2 flex items-center gap-1.5" role="group" aria-label="Choose a featured role">
          {jobs.map((j, i) => (
            <button
              key={j.slug}
              type="button"
              onClick={() => move(i)}
              aria-label={`Show role ${i + 1}: ${j.title}`}
              aria-current={i === index % n ? 'true' : undefined}
              className="flex h-6 w-6 items-center justify-center rounded-full"
            >
              <span
                className={`block h-2 rounded-full transition-[width,background-color] duration-300 ${i === index % n ? 'w-5 bg-midnight dark:bg-lime' : 'w-2 bg-ink/30'}`}
              />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------ ticker
function tickerItems(stats: PublicStats): { label: string; value: string }[] {
  return [
    { label: 'Open roles', value: String(stats.open_roles) },
    { label: 'Companies hiring', value: String(stats.companies_hiring) },
    {
      label: 'Typical time to hire',
      value: stats.median_days_to_hire === null ? 'No hires yet' : `${Math.round(stats.median_days_to_hire)} days`,
    },
    { label: 'New jobs this week', value: String(stats.new_this_week) },
  ];
}

/**
 * Live numbers from GET /api/public/stats on a glass bar that scrolls slowly. Screen readers get one plain
 * list; the moving copy is decoration. Hover or focus pauses it, and "Pause moving text" stops it and the
 * marquee dividers on the page (WCAG 2.2.2). With "Reduce motion" it is a still row.
 */
export function Ticker({ stats, paused, onPause }: { stats: PublicStats; paused: boolean; onPause: (paused: boolean) => void }) {
  const still = useStill();
  const items = tickerItems(stats);
  const row = (hidden: boolean) =>
    items.map((it) => (
      <span key={`${it.label}${hidden ? '-copy' : ''}`} className="flex shrink-0 items-center gap-2 px-6 text-sm">
        <span className="h-2 w-2 rounded-full bg-lime ring-2 ring-midnight/30" aria-hidden="true" />
        <span className="font-display text-base font-bold tabular-nums text-ink">{it.value}</span>
        <span className="text-ink-soft">{it.label.toLowerCase()}</span>
      </span>
    ));
  return (
    <section aria-label="Hiring right now" className="glass-strong flex items-center gap-2 rounded-xl2 py-2 pl-2 pr-2">
      <span className="hidden shrink-0 rounded-full bg-midnight px-3 py-1 text-xs font-bold uppercase tracking-wide text-lime sm:inline">
        Live
      </span>
      {still ? (
        <ul className="flex flex-1 flex-wrap justify-center gap-y-1">
          {items.map((it) => (
            <li key={it.label} className="flex items-center gap-2 px-3 text-sm">
              <span className="font-display text-base font-bold tabular-nums text-ink">{it.value}</span>
              <span className="text-ink-soft">{it.label.toLowerCase()}</span>
            </li>
          ))}
        </ul>
      ) : (
        <>
          <ul className="sr-only">
            {items.map((it) => (
              <li key={it.label}>
                {it.label}: {it.value}
              </li>
            ))}
          </ul>
          <div className="marquee flex-1" aria-hidden="true" style={{ ['--marquee-duration' as string]: '32s' }}>
            <div className="marquee-track">
              {row(false)}
              {row(true)}
            </div>
          </div>
          <button
            type="button"
            className="flex h-9 shrink-0 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-ink-soft hover:bg-ink/5"
            aria-pressed={paused}
            onClick={() => onPause(!paused)}
          >
            <Icon name={paused ? 'play' : 'pause'} className="h-4 w-4" />
            <span className="hidden sm:inline">{paused ? 'Play' : 'Pause'} moving text</span>
            <span className="sr-only sm:hidden">{paused ? 'Play' : 'Pause'} moving text</span>
          </button>
        </>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------ marquee divider
const JOURNEY_WORDS = ['APPLY', 'ASSESS', 'INTERVIEW', 'OFFER', 'ONBOARD', 'GROW'];

/** Large outlined words drifting slowly between home sections. Decorative: hidden from screen readers. */
export function MarqueeDivider({ reverse = false }: { reverse?: boolean }) {
  const line = JOURNEY_WORDS.join(' · ');
  return (
    <div aria-hidden="true" className="marquee my-10 select-none sm:my-14" style={{ ['--marquee-duration' as string]: '70s' }}>
      <div className="marquee-track" style={reverse ? { animationDirection: 'reverse' } : undefined}>
        {[0, 1].map((k) => (
          <span key={k} className="outline-text whitespace-nowrap pr-10 font-display text-5xl font-bold tracking-tight sm:text-7xl">
            {line} ·
          </span>
        ))}
      </div>
    </div>
  );
}
