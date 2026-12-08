import { useEffect, useId, useRef, useState } from 'react';
import { useQueries, useQuery } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'framer-motion';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { useStill } from '@/lib/appearance';
import { assistant } from '@/lib/brand';
import { COMPARE_LIMIT, itemFrom, SHORTLIST_LIMIT, useShortlist, type ShortlistItem } from '@/lib/shortlist';
import type { ProfileData, PublicJob } from '@/lib/types';
import { Dialog } from './Dialog';
import { Icon } from './Icon';
import { buttonClass, Button } from './ui';

/*
 * "Your shortlist" (UI Part 2, D-157): + on a job card adds it to a floating glass tray; "Compare" puts up
 * to three side by side. Saved in this browser (lib/shortlist.ts). Motion: the tray's count badge pops and
 * the panel slides up; with "Reduce motion" both simply appear.
 */

/** The round + button on a job card (sits above the card's full-card link). */
export function ShortlistToggle({ job }: { job: PublicJob }) {
  const { user } = useAuth();
  const list = useShortlist(user?.id);
  const on = list.has(job.slug);
  const [full, setFull] = useState(false);
  return (
    <button
      type="button"
      aria-pressed={on}
      aria-label={on ? `Remove ${job.title} from your shortlist` : `Add ${job.title} to your shortlist`}
      title={full ? `Your shortlist holds ${SHORTLIST_LIMIT} jobs. Remove one first.` : on ? 'In your shortlist' : 'Add to your shortlist'}
      onClick={() => {
        if (on) list.remove(job.slug);
        else setFull(!list.add(itemFrom(job)));
      }}
      className={`press relative z-10 flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-[transform,background-color] duration-200 hover:scale-105 ${
        on ? 'border-midnight/40 bg-lime text-midnight shadow-glow-lime' : 'icon-btn border-transparent text-ink'
      }`}
    >
      <Icon name={on ? 'check' : 'plus'} className="h-5 w-5" />
    </button>
  );
}

function useProfileSkills(enabled: boolean) {
  const profile = useQuery({
    queryKey: ['profile'],
    queryFn: () => api<ProfileData>('/profile'),
    enabled,
    staleTime: 60_000,
  });
  return new Set((profile.data?.skills ?? []).map((s) => s.toLowerCase()));
}

/** Side by side: CTC, location, work mode, required skills (with your match when signed in), hiring steps. */
export function CompareDialog({ items, onClose }: { items: ShortlistItem[]; onClose: () => void }) {
  const { user } = useAuth();
  const mine = useProfileSkills(Boolean(user));
  const details = useQueries({
    queries: items.map((item) => ({
      queryKey: ['public-job', item.slug],
      queryFn: () => api<PublicJob>(`/public/jobs/${item.slug}`),
      staleTime: 60_000,
    })),
  });
  const rows: { label: string; cell: (item: ShortlistItem, job?: PublicJob) => React.ReactNode }[] = [
    { label: 'CTC range', cell: (item, job) => job?.ctc?.label ?? item.ctc ?? 'Not shared' },
    { label: 'Location', cell: (item, job) => job?.location.name ?? item.location },
    { label: 'Work mode', cell: (item, job) => job?.work_mode_label ?? item.work_mode_label },
    {
      label: user ? 'Required skills (✓ on your profile)' : 'Required skills',
      cell: (item, job) => {
        const skills = job?.required_skills.map((s) => s.name) ?? item.skills;
        const matched = skills.filter((s) => mine.has(s.toLowerCase())).length;
        return (
          <>
            <ul className="flex flex-wrap gap-1">
              {skills.map((s) => {
                const have = mine.has(s.toLowerCase());
                return (
                  <li
                    key={s}
                    className={`rounded-full border px-2 py-0.5 text-xs font-medium ${have ? 'border-success/40 bg-success-soft text-success' : 'border-ink/15 text-ink-soft'}`}
                  >
                    {have && <span aria-hidden="true">✓ </span>}
                    {s}
                    {have && <span className="sr-only"> (on your profile)</span>}
                  </li>
                );
              })}
            </ul>
            {user && skills.length > 0 && (
              <p className="mt-1 text-xs text-muted">
                You match {matched} of {skills.length}.
              </p>
            )}
          </>
        );
      },
    },
    {
      label: 'Hiring steps',
      cell: (_item, job) =>
        job?.hiring_process && job.hiring_process.length > 0 ? (
          <ol className="list-decimal space-y-0.5 pl-4 text-xs">
            {job.hiring_process.map((h) => (
              <li key={h.step}>{h.step}</li>
            ))}
          </ol>
        ) : (
          <span className="text-xs text-muted">{job ? 'Shown on the job page.' : 'Loading…'}</span>
        ),
    },
  ];
  return (
    <Dialog title="Compare jobs" description={`${items.length} jobs side by side.`} onClose={onClose} wide>
      <div className="-mx-1 overflow-x-auto px-1" role="region" aria-label="Comparison (scrolls sideways)" tabIndex={0}>
        <table className="w-full min-w-[36rem] border-separate border-spacing-x-2 text-left text-sm">
          <caption className="sr-only">Your shortlisted jobs compared</caption>
          <thead>
            <tr>
              <td className="w-32" />
              {items.map((item) => (
                <th key={item.slug} scope="col" className="glass-subtle rounded-t-xl p-3 align-top">
                  <span className="block font-display font-semibold text-ink">{item.title}</span>
                  <span className="block text-xs font-normal text-ink-soft">{item.company || item.department}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <th scope="row" className="py-2 pr-2 align-top text-xs font-semibold uppercase tracking-wide text-muted">
                  {row.label}
                </th>
                {items.map((item, i) => (
                  <td key={item.slug} className="glass-subtle p-3 align-top text-ink">
                    {row.cell(item, details[i]?.data)}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <td />
              {items.map((item) => (
                <td key={item.slug} className="glass-subtle rounded-b-xl p-3">
                  <div className="flex flex-col gap-2">
                    <Link to={`/jobs/${item.slug}/apply`} className={buttonClass('primary', 'min-h-10')}>
                      Apply<span className="sr-only"> to {item.title}</span>
                    </Link>
                    <Link to={`/jobs/${item.slug}/apply-chat`} className={buttonClass('secondary', 'min-h-10')}>
                      Apply with {assistant.name}
                      <span className="sr-only"> to {item.title}</span>
                    </Link>
                  </div>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </Dialog>
  );
}

/** The floating tray (bottom left): count badge, mini list, compare up to three. Hidden while empty
 * unless `always` (the jobs pages). */
export function ShortlistTray({ always = false }: { always?: boolean }) {
  const { user } = useAuth();
  const list = useShortlist(user?.id);
  const still = useStill();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const panelId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  // Forget compare picks that were removed from the list.
  const items = list.items;
  useEffect(
    () =>
      setChosen((c) => {
        const kept = c.filter((slug) => items.some((i) => i.slug === slug));
        return kept.length === c.length ? c : kept;
      }),
    [items],
  );
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLElement>('h2')?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !comparing) {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, comparing]);

  const count = list.items.length;
  if (count === 0 && !always && !open) return null;
  const toggle = (slug: string, on: boolean) =>
    setChosen((c) => (on ? (c.length < COMPARE_LIMIT ? [...c, slug] : c) : c.filter((s) => s !== slug)));
  const picks = list.items.filter((i) => chosen.includes(i.slug));

  return (
    <div className="fixed bottom-4 left-4 z-40 sm:bottom-6 sm:left-6">
      <AnimatePresence>
        {open && (
          <motion.div
            ref={panel}
            id={panelId}
            role="region"
            aria-label="Your shortlist"
            initial={still ? false : { opacity: 0, y: 12, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={still ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, y: 12 }}
            transition={{ duration: 0.2, ease: 'easeOut' }}
            className="glass-strong absolute bottom-16 left-0 w-[min(22rem,calc(100vw-2rem))] rounded-xl2 p-4 shadow-lift"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 tabIndex={-1} className="font-display text-lg font-semibold text-ink focus:outline-none">
                Your shortlist
              </h2>
              <button
                type="button"
                className="icon-btn flex h-9 w-9 items-center justify-center rounded-full"
                aria-label="Close the shortlist"
                onClick={() => {
                  setOpen(false);
                  trigger.current?.focus();
                }}
              >
                <Icon name="close" className="h-4 w-4" />
              </button>
            </div>
            {count === 0 ? (
              <p className="mt-2 text-sm text-ink-soft">Press + on any job card to keep it here and compare up to {COMPARE_LIMIT}.</p>
            ) : (
              <>
                <p className="mt-1 text-xs text-muted" id={`${panelId}-hint`}>
                  Tick up to {COMPARE_LIMIT} to compare. {user ? 'Saved for you in this browser.' : 'Saved in this browser.'}
                </p>
                <ul className="mt-3 flex max-h-72 flex-col gap-2 overflow-y-auto pr-1">
                  {list.items.map((item) => {
                    const on = chosen.includes(item.slug);
                    const disabled = !on && chosen.length >= COMPARE_LIMIT;
                    return (
                      <li key={item.slug} className="glass-subtle flex items-start gap-3 rounded-xl p-2.5">
                        <input
                          type="checkbox"
                          className="mt-1 h-5 w-5 accent-primary"
                          checked={on}
                          disabled={disabled}
                          onChange={(e) => toggle(item.slug, e.target.checked)}
                          aria-label={`Compare ${item.title}`}
                          aria-describedby={`${panelId}-hint`}
                        />
                        <div className="min-w-0 flex-1">
                          <Link to={`/jobs/${item.slug}`} className="block truncate font-semibold text-ink hover:underline">
                            {item.title}
                          </Link>
                          <p className="truncate text-xs text-ink-soft">
                            {[item.company, item.location, item.ctc].filter(Boolean).join(' · ')}
                          </p>
                        </div>
                        <button
                          type="button"
                          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-ink-soft hover:bg-ink/5"
                          aria-label={`Remove ${item.title} from your shortlist`}
                          onClick={() => list.remove(item.slug)}
                        >
                          <Icon name="close" className="h-4 w-4" />
                        </button>
                      </li>
                    );
                  })}
                </ul>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button disabled={picks.length < 2} onClick={() => setComparing(true)}>
                    Compare{picks.length ? ` (${picks.length})` : ''}
                  </Button>
                  <Button variant="ghost" onClick={() => list.clear()}>
                    Clear all
                  </Button>
                </div>
              </>
            )}
          </motion.div>
        )}
      </AnimatePresence>
      <button
        ref={trigger}
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((o) => !o)}
        className="glass-pill press relative inline-flex min-h-12 items-center gap-2 rounded-full px-4 font-semibold text-ink shadow-lift"
      >
        <Icon name="layers" className="h-5 w-5" />
        Shortlist
        <motion.span
          key={count}
          initial={still || count === 0 ? false : { scale: 0.6 }}
          animate={{ scale: 1 }}
          transition={{ type: 'spring', stiffness: 500, damping: 18 }}
          className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-lime px-1.5 text-xs font-bold text-midnight"
        >
          {count}
          <span className="sr-only"> {count === 1 ? 'job' : 'jobs'}</span>
        </motion.span>
      </button>
      {comparing && picks.length > 1 && <CompareDialog items={picks} onClose={() => setComparing(false)} />}
    </div>
  );
}
