import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { api } from '@/lib/api';
import { useStill } from '@/lib/appearance';
import { assistant } from '@/lib/brand';
import type { MapJob, NextRole } from '@/lib/growth';
import type { Presence, TeamDays } from '@/lib/hr';
import type { Role } from '@/lib/policy';
import { profileChecklist, type Anomaly, type Severity } from '@/lib/roleData';
import type { CandidateApplication, ProfileData } from '@/lib/types';
import { CountUp, WhenVisible } from './motion';
import { Icon } from './Icon';
import { buttonClass } from './ui';

/*
 * Signature sections for the signed-in pages (UI Part 2, docs/DESIGN.md "Motion catalogue"). Each one
 * reads data the page already has, or one existing read-only endpoint; nothing here writes.
 */

// ------------------------------------------------------------------------------------------ profile
/** whileInView where the browser can watch scrolling; otherwise the final state at once (jsdom, old browsers). */
function onSeen<T extends Record<string, number>>(from: T, to: T, still: boolean) {
  const observe = typeof window !== 'undefined' && 'IntersectionObserver' in window;
  if (still || !observe) return { initial: false as const, animate: to };
  return { initial: from, whileInView: to, viewport: { once: true } };
}

/** A ring that draws to the real percentage the first time it is seen (still with "Reduce motion"). */
export function CompletenessRing({ percent, size = 112 }: { percent: number; size?: number }) {
  const still = useStill();
  const r = 44;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden="true">
        <circle cx="50" cy="50" r={r} fill="none" strokeWidth="9" className="stroke-ink/10" />
        <motion.circle
          cx="50"
          cy="50"
          r={r}
          fill="none"
          strokeWidth="9"
          strokeLinecap="round"
          stroke="#B9F12F"
          {...onSeen({ pathLength: 0 }, { pathLength: percent / 100 }, still)}
          transition={{ duration: 1.1, ease: 'easeOut' }}
        />
      </svg>
      <span className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-display text-2xl font-bold tabular-nums text-ink">
          <CountUp value={percent} />%
        </span>
        <span className="text-[11px] font-semibold uppercase tracking-wide text-muted">complete</span>
      </span>
    </div>
  );
}

function initialsOf(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('');
}

/** Candidates: the three jobs they are closest to. Employees: the levels above them. */
function CareerPreview({ role }: { role: Role }) {
  const still = useStill();
  const candidate = role === 'candidate';
  const map = useQuery({
    queryKey: ['career-map'],
    queryFn: () => api<{ jobs: MapJob[] }>('/career/map'),
    enabled: candidate,
    retry: false,
  });
  const next = useQuery({
    queryKey: ['next-role'],
    queryFn: () => api<NextRole>('/career/next-role'),
    enabled: role === 'employee',
    retry: false,
  });
  const stops: { name: string; note: string; to?: string }[] = candidate
    ? (map.data?.jobs ?? []).slice(0, 3).map((j) => ({ name: j.title, note: `${j.band_label} · ${j.score}`, to: `/career/jobs/${j.id}` }))
    : (next.data?.levels ?? [])
        .slice(0, 3)
        .map((l) => ({
          name: l.titles[0] ?? l.level,
          note: `${l.level} · ${l.missing.length} ${l.missing.length === 1 ? 'skill' : 'skills'} to learn`,
        }));
  if (stops.length === 0) return null;
  const here = candidate ? 'You today' : (next.data?.current_level ?? 'Your level');
  return (
    <div className="mt-5">
      <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-primary-strong">Your career map</h3>
      <ol className="mt-2 flex flex-wrap items-stretch gap-2" aria-label="Career path preview">
        <li className="glass-pill flex items-center gap-2 rounded-full px-3 py-1.5 text-sm font-semibold text-ink">
          <span className="h-2.5 w-2.5 rounded-full bg-lime ring-2 ring-midnight/40" aria-hidden="true" />
          {here}
        </li>
        {stops.map((s, i) => (
          <motion.li
            key={s.name + i}
            className="flex items-center gap-2"
            {...onSeen({ opacity: 0, x: -8 }, { opacity: 1, x: 0 }, still)}
            transition={{ delay: 0.15 + i * 0.12 }}
          >
            <Icon name="arrow" className="h-4 w-4 text-muted" />
            <span className="glass-subtle rounded-xl px-3 py-1.5 text-sm">
              {s.to ? (
                <Link to={s.to} className="font-semibold text-ink hover:underline">
                  {s.name}
                </Link>
              ) : (
                <span className="font-semibold text-ink">{s.name}</span>
              )}
              <span className="block text-xs text-ink-soft">{s.note}</span>
            </span>
          </motion.li>
        ))}
      </ol>
      <Link to="/career" className="mt-2 inline-block text-sm font-semibold text-primary-strong underline">
        Open your career map
      </Link>
    </div>
  );
}

/** The profile's hero card: avatar, name, completeness ring, floating skill chips and the career path. */
export function ProfileHero({ p, role, photoVersion = 0 }: { p: ProfileData; role: Role | undefined; photoVersion?: number }) {
  const still = useStill();
  const items = profileChecklist(p, role);
  const done = items.filter((i) => i.done).length;
  const percent = Math.round((done / items.length) * 100);
  const missing = items.filter((i) => !i.done).slice(0, 3);
  return (
    <section aria-labelledby="profile-hero-name" className="glass-strong relative mb-6 overflow-hidden rounded-xl2 p-5 sm:p-6">
      <span aria-hidden="true" className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-lime/25 blur-3xl" />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center">
        {p.has_photo ? (
          <img
            src={`/api/profile/photo?v=${photoVersion}`}
            alt=""
            width={96}
            height={96}
            className="h-24 w-24 shrink-0 rounded-full object-cover ring-4 ring-lime/70"
          />
        ) : (
          <span
            aria-hidden="true"
            className="flex h-24 w-24 shrink-0 items-center justify-center rounded-full bg-midnight font-display text-3xl font-bold text-lime ring-4 ring-lime/50"
          >
            {initialsOf(p.full_name)}
          </span>
        )}
        <div className="min-w-0 flex-1">
          <h2 id="profile-hero-name" className="font-display text-2xl font-semibold text-ink">
            {p.full_name}
          </h2>
          <p className="text-ink-soft">{[p.headline || p.employee?.designation, p.role_label].filter(Boolean).join(' · ')}</p>
          {p.skills.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-2" aria-label="Your skills">
              {p.skills.slice(0, 8).map((s, i) => (
                <li key={s}>
                  <span className={`skill-chip ${still ? '' : 'animate-float'}`} style={{ animationDelay: `${i * 0.45}s` }}>
                    {s}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex items-center gap-4 sm:flex-col sm:items-center">
          <CompletenessRing percent={percent} />
          <p className="max-w-[12rem] text-xs text-ink-soft sm:text-center">
            {missing.length === 0 ? 'Everything is filled in.' : `Still to add: ${missing.map((m) => m.label.toLowerCase()).join(', ')}.`}
          </p>
        </div>
      </div>
      {(role === 'candidate' || role === 'employee') && <CareerPreview role={role} />}
    </section>
  );
}

// ------------------------------------------------------------------------------------------ candidate
/** "Today on TalentPath": the one most useful next step (an open assignment, joining documents) or the
 * job the person is closest to on their career map. */
export function TodayCard({ apps }: { apps: CandidateApplication[] }) {
  const still = useStill();
  const map = useQuery({ queryKey: ['career-map'], queryFn: () => api<{ jobs: MapJob[] }>('/career/map'), retry: false });
  const task = apps.find((a) => a.assignment && ['open', 'in_progress'].includes(a.assignment.state) && a.assignment.link);
  const docs = apps.find((a) => a.onboarding);
  const best = map.data?.jobs?.[0];
  let body: { kicker: string; title: string; text: string; to: string; cta: string } | null = null;
  if (task?.assignment?.link) {
    body = {
      kicker: 'Your next step',
      title: `Assignment for ${task.job.title}`,
      text: `Open until ${task.assignment.window_label}. It takes ${task.assignment.duration_minutes} minutes once you start.`,
      to: task.assignment.link,
      cta: task.assignment.state === 'in_progress' ? 'Continue the assignment' : 'Open the assignment',
    };
  } else if (docs) {
    body = {
      kicker: 'Your next step',
      title: 'Upload your joining documents',
      text: `HR reviews each one for ${docs.job.title}.`,
      to: '/candidate/onboarding',
      cta: 'Upload documents',
    };
  } else if (best) {
    body = {
      kicker: 'Best match today',
      title: best.title,
      text: `${best.band_label} fit (${best.score}) · ${best.department} · ${best.location}`,
      to: `/career/jobs/${best.id}`,
      cta: 'See how you match',
    };
  }
  if (!body) return null;
  return (
    <motion.section
      aria-labelledby="today-heading"
      // With "Reduce motion" it is simply there (a fade would also leave text half-transparent for a moment).
      initial={still ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      className="relative mb-6 overflow-hidden rounded-xl2 bg-midnight p-5 text-[#F2F0E9] shadow-lift sm:p-6"
    >
      <span aria-hidden="true" className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-lime/30 blur-3xl" />
      <p className="relative text-xs font-semibold uppercase tracking-[0.14em] text-lime">Today on TalentPath · {body.kicker}</p>
      <h2 id="today-heading" className="relative mt-1 font-display text-2xl font-semibold text-[#FFFFFF]">
        {body.title}
      </h2>
      <p className="relative mt-1 text-[#CFDDE5]">{body.text}</p>
      <Link to={body.to} className={buttonClass('primary', 'relative mt-4')}>
        {body.cta} <Icon name="arrow" className="h-4 w-4" />
      </Link>
    </motion.section>
  );
}

/**
 * Before and after: the candidate's original bullet points and HIRA's suggested rewrites, revealed by a
 * slider (an accessible range input; arrow keys move it in 5 % steps). The reveal is a transform: the
 * rewrite layer slides in from the right inside a clipping frame.
 */
export function CompareSlider({ before, after }: { before: string[]; after: string[] }) {
  const id = useId();
  const [pos, setPos] = useState(50);
  const Layer = ({ title, lines, tone }: { title: string; lines: string[]; tone: 'before' | 'after' }) => (
    <div className={`h-full p-4 ${tone === 'after' ? 'bg-primary-soft' : 'bg-canvas'}`}>
      <p className={`text-xs font-semibold uppercase tracking-wide ${tone === 'after' ? 'text-primary-strong' : 'text-muted'}`}>{title}</p>
      <ul className="mt-2 space-y-2 text-sm text-ink">
        {lines.map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ul>
    </div>
  );
  return (
    <div className="mt-3">
      <div className="relative grid overflow-hidden rounded-xl border border-ink/10" aria-hidden="true">
        <div className="[grid-area:1/1]">
          <Layer title="Your resume" lines={before} tone="before" />
        </div>
        {/* The rewrite layer: the frame moves right by `pos`, its content moves back by the same amount. */}
        <div className="overflow-hidden [grid-area:1/1]" style={{ transform: `translateX(${pos}%)` }}>
          <div className="h-full" style={{ transform: `translateX(-${pos}%)` }}>
            <Layer title={`${assistant.name}'s rewrite`} lines={after} tone="after" />
          </div>
        </div>
        <span className="pointer-events-none absolute inset-y-0 w-0.5 bg-midnight" style={{ left: `${pos}%` }}>
          <span className="absolute left-1/2 top-1/2 flex h-8 w-8 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-lime text-midnight shadow-glow-lime">
            <Icon name="columns" className="h-4 w-4" />
          </span>
        </span>
      </div>
      <label htmlFor={id} className="mt-2 block text-sm font-semibold text-ink">
        Before and after: slide to compare
      </label>
      <input
        id={id}
        type="range"
        min={0}
        max={100}
        step={5}
        value={pos}
        onChange={(e) => setPos(Number(e.target.value))}
        onKeyDown={(e) => {
          // The same keys as a native slider, handled here so every browser moves in the same 5 % steps.
          const next = {
            ArrowLeft: pos - 5,
            ArrowDown: pos - 5,
            ArrowRight: pos + 5,
            ArrowUp: pos + 5,
            Home: 0,
            End: 100,
            PageDown: pos - 25,
            PageUp: pos + 25,
          }[e.key];
          if (next === undefined) return;
          e.preventDefault();
          setPos(Math.max(0, Math.min(100, next)));
        }}
        aria-valuetext={`${pos}% your resume, ${100 - pos}% ${assistant.name}'s rewrite`}
        className="mt-1 w-full accent-[#0B3048]"
      />
      {/* The same text for screen readers, in order. */}
      <div className="sr-only">
        <p>Your resume:</p>
        <ul>
          {before.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
        <p>{assistant.name}'s rewrite:</p>
        <ul>
          {after.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ recruiter
function useInert(on: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!ref.current) return;
    if (on) ref.current.setAttribute('inert', '');
    else ref.current.removeAttribute('inert');
  }, [on]);
  return ref;
}

/** A card with a back face: turns over (rotateY) on its button; the hidden face takes no focus. */
export function FlipCard({
  flipped,
  front,
  back,
  className = '',
}: {
  flipped: boolean;
  front: ReactNode;
  back: ReactNode;
  className?: string;
}) {
  const frontRef = useInert(flipped);
  const backRef = useInert(!flipped);
  return (
    <div className={`flip ${flipped ? 'is-flipped' : ''} ${className}`}>
      <div className="flip-inner relative">
        <div ref={frontRef} className="flip-face" aria-hidden={flipped || undefined}>
          {front}
        </div>
        {/* The back keeps the front's size and scrolls if it has more to say. */}
        <div ref={backRef} className="flip-face flip-back absolute inset-0 overflow-y-auto rounded-xl" aria-hidden={!flipped || undefined}>
          {back}
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ HR
/**
 * A mini stepped path: one node per item; finished ones turn lime with a tick that draws in, ones waiting
 * for review get a ring. More than ten items fall back to a bar.
 */
export function StepPath({ total, done, review = 0, label }: { total: number; done: number; review?: number; label: string }) {
  const still = useStill();
  if (total <= 0) return null;
  const text = `${label}: ${done} of ${total} done${review ? `, ${review} to review` : ''}`;
  if (total > 10) {
    const pct = Math.round((done / total) * 100);
    return (
      <div role="img" aria-label={text} className="h-2.5 overflow-hidden rounded-full bg-canvas-deep">
        <div className="h-full rounded-full bg-lime ring-1 ring-midnight/20" style={{ width: `${pct}%` }} />
      </div>
    );
  }
  return (
    <div>
      <p className="mb-1.5 text-xs font-semibold text-ink-soft">
        {label}: {done} of {total} done
        {review ? ` · ${review} to review` : ''}
      </p>
      <ol className="flex items-center" aria-hidden="true">
        {Array.from({ length: total }, (_, i) => {
          const state = i < done ? 'done' : i < done + review ? 'review' : 'todo';
          return (
            <li key={i} className="flex flex-1 items-center last:flex-none">
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full border-2 ${
                  state === 'done'
                    ? 'border-midnight/50 bg-lime'
                    : state === 'review'
                      ? 'border-primary bg-white'
                      : 'border-ink/20 bg-white/60'
                }`}
              >
                {state === 'done' && (
                  <svg
                    viewBox="0 0 24 24"
                    className="h-3.5 w-3.5"
                    fill="none"
                    stroke="#0B3048"
                    strokeWidth={3}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <motion.path
                      d="m5 12 4.5 4.5L19 7"
                      {...onSeen({ pathLength: 0 }, { pathLength: 1 }, still)}
                      transition={{ delay: 0.1 + i * 0.12, duration: 0.35 }}
                    />
                  </svg>
                )}
                {state === 'review' && <span className="h-2 w-2 rounded-full bg-primary" />}
              </span>
              {i < total - 1 && <span className={`mx-0.5 h-0.5 flex-1 rounded-full ${i < done - 1 ? 'bg-lime' : 'bg-ink/15'}`} />}
            </li>
          );
        })}
      </ol>
      <p className="sr-only">{text}</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ manager
const PRESENCE: Record<Presence, { label: string; dot: string }> = {
  checked_in: { label: 'Checked in', dot: 'bg-success' },
  remote: { label: 'Remote', dot: 'bg-primary' },
  on_leave: { label: 'On leave', dot: 'bg-warning' },
  off: { label: 'Day off', dot: 'bg-ink/30' },
  not_checked_in: { label: 'Not checked in', dot: 'bg-danger' },
  unknown: { label: 'No record', dot: 'bg-ink/20' },
};

const HEAT: Record<string, { label: string; short: string; cls: string }> = {
  present_office: { label: 'In the office', short: '', cls: 'bg-[#1B6B41]/80' },
  present_remote: { label: 'Remote', short: 'R', cls: 'bg-[#0E5270] text-[#FFFFFF]' },
  leave: { label: 'On leave', short: 'L', cls: 'bg-[#E9B949] text-[#0B3048]' },
  absent: { label: 'Absent', short: 'A', cls: 'bg-[#B42318] text-[#FFFFFF]' },
  today: { label: 'Today, not checked in yet', short: '·', cls: 'bg-ink/10 text-ink' },
  weekly_off: { label: 'Weekly off', short: '', cls: 'bg-ink/5' },
  holiday: { label: 'Holiday', short: 'H', cls: 'bg-ink/10 text-ink-soft' },
  working: { label: 'Working day', short: '', cls: 'bg-ink/5' },
};

function heatKey(d: TeamDays['members'][number]['days'][number]) {
  return d.status === 'present' ? (d.mode === 'remote' ? 'present_remote' : 'present_office') : d.status;
}

/** Team cards with today's presence, then a month heatmap that fills in when it scrolls into view. */
export function TeamPresence({ month }: { month: string }) {
  const query = useQuery({
    queryKey: ['attendance-team-days', month],
    queryFn: () => api<TeamDays>(`/attendance/team/days?month=${month}`),
  });
  const still = useStill();
  if (!query.data || query.data.members.length === 0) return null;
  const { members, today } = query.data;
  const dates = members[0]?.days.map((d) => d.date) ?? [];
  return (
    <section className="mt-6" aria-labelledby="presence-heading">
      <h2 id="presence-heading" className="font-display text-xl font-semibold text-ink">
        {query.data.scope === 'all' ? 'Everyone today' : 'My team today'}
      </h2>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {members.map((m, i) => {
          const p = PRESENCE[m.today] ?? PRESENCE.unknown;
          return (
            <motion.li
              key={m.employee}
              initial={still ? false : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: Math.min(i, 10) * 0.04 }}
              className="glass lift flex items-center gap-3 rounded-xl2 p-3"
            >
              <span
                className="relative flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-midnight font-display text-sm font-bold text-lime"
                aria-hidden="true"
              >
                {initialsOf(m.name)}
                <span className={`presence-dot absolute -bottom-0.5 -right-0.5 ${p.dot}`} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold text-ink">{m.name}</span>
                <span className="block truncate text-xs text-ink-soft">{m.designation}</span>
              </span>
              <span className="shrink-0 rounded-full bg-white/70 px-2 py-0.5 text-xs font-semibold text-ink">{p.label}</span>
            </motion.li>
          );
        })}
      </ul>
      {dates.length > 0 && (
        <WhenVisible className="glass mt-4 rounded-xl2 p-4">
          <h3 className="font-display text-base font-semibold text-ink">Attendance this month</h3>
          <div className="mt-2 overflow-x-auto" role="region" aria-label="Team attendance heatmap (scrolls sideways)" tabIndex={0}>
            <table className="border-separate border-spacing-0.5 text-[10px]">
              <caption className="sr-only">Each person's attendance by day; the letter in a square gives the status.</caption>
              <thead>
                <tr>
                  <th scope="col" className="sr-only">
                    Person
                  </th>
                  {dates.map((d) => (
                    <th key={d} scope="col" className={`w-5 text-center font-semibold ${d === today ? 'text-ink' : 'text-muted'}`}>
                      {Number(d.slice(8))}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {members.map((m) => (
                  <tr key={m.employee}>
                    <th scope="row" className="whitespace-nowrap pr-2 text-left text-xs font-medium text-ink">
                      {m.name}
                    </th>
                    {m.days.map((d, c) => {
                      const h = HEAT[heatKey(d)] ?? HEAT.working;
                      return (
                        <td key={d.date} className="p-0">
                          <span
                            className={`heat-cell flex h-5 w-5 items-center justify-center rounded font-bold ${h.cls} ${d.date === today ? 'ring-2 ring-midnight/60' : ''}`}
                            style={{ ['--i' as string]: c }}
                            title={`${d.date}: ${h.label}`}
                          >
                            <span aria-hidden="true">{h.short}</span>
                            <span className="sr-only">
                              {d.date}: {h.label}
                            </span>
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-soft" aria-label="Key">
            {['present_office', 'present_remote', 'leave', 'absent', 'holiday', 'weekly_off'].map((k) => (
              <li key={k} className="flex items-center gap-1.5">
                <span className={`flex h-4 w-4 items-center justify-center rounded text-[9px] font-bold ${HEAT[k].cls}`} aria-hidden="true">
                  {HEAT[k].short}
                </span>
                {HEAT[k].label}
              </li>
            ))}
          </ul>
        </WhenVisible>
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------------ employee
// ------------------------------------------------------------------------------------------ admin
const SEVERITY_STYLE: Record<Severity, string> = {
  High: 'border-danger/40 bg-danger-soft text-danger',
  Medium: 'border-warning/40 bg-warning-soft text-warning',
  Low: 'border-ink/20 bg-white text-ink-soft',
};

/** The anomaly list: items slide in when seen; severity is a word and a shape, not only a colour. */
export function AnomalyList({ items }: { items: Anomaly[] }) {
  const still = useStill();
  if (items.length === 0)
    return <p className="glass rounded-xl2 p-4 text-sm text-ink-soft">No open anomalies. Payroll flags and email problems appear here.</p>;
  return (
    <ul className="flex flex-col gap-2">
      {items.map((a, i) => (
        <motion.li
          key={a.key}
          {...onSeen({ opacity: 0, x: -24 }, { opacity: 1, x: 0 }, still)}
          transition={{ delay: Math.min(i, 8) * 0.06, duration: 0.3 }}
          className="glass flex items-start gap-3 rounded-xl2 p-3"
        >
          <span
            className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-bold ${SEVERITY_STYLE[a.severity]}`}
          >
            <span aria-hidden="true">{a.severity === 'High' ? '▲' : a.severity === 'Medium' ? '◆' : '●'}</span>
            {a.severity}
          </span>
          <span className="min-w-0 flex-1">
            <Link to={a.to} className="font-semibold text-ink hover:underline">
              {a.title}
            </Link>
            <span className="block text-sm text-ink-soft">{a.detail}</span>
          </span>
        </motion.li>
      ))}
    </ul>
  );
}
