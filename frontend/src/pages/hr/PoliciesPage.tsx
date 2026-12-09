import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useLocation } from 'react-router-dom';
import type { BookPage } from '@/components/FlipBook';

// Loaded on demand (the home page loads it the same way), so it is one small chunk, not part of the main bundle.
const FlipBook = lazy(() => import('@/components/FlipBook').then((m) => ({ default: m.FlipBook })));
import { ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { day, WEEKDAY_NAMES, type Policies } from '@/lib/hr';

/** Handbook, my location's leave rules, shift and holidays. Ask HIRA links here with #anchors. */
export function PoliciesPage() {
  useDocumentTitle('Policies and holidays');
  const { hash } = useLocation();
  const query = useQuery({ queryKey: ['hr-policies'], queryFn: () => api<Policies>('/hr/policies') });
  const pages = useMemo<BookPage[]>(
    () =>
      chapters(query.data?.handbook ?? []).map(([chapter, sections], i) => ({
        key: chapter || `handbook-${i}`,
        kicker: `Chapter ${i + 1}`,
        heading: chapter || 'Handbook',
        sections: sections.map((sec) => ({
          id: sec.slug,
          title: sec.title,
          body: sec.body,
          badge: sec.audience === 'hr' ? 'HR only' : undefined,
        })),
      })),
    [query.data],
  );
  // Ask HIRA links to a handbook section (#slug): open the book at the page that holds it.
  const target = hash.slice(1);
  const linkedPage = pages.findIndex((p) => p.sections.some((sec) => sec.id === target));
  const [bookPage, setBookPage] = useState<number | undefined>(undefined);
  const [bookReady, setBookReady] = useState(false);
  useEffect(() => {
    if (linkedPage >= 0) setBookPage(linkedPage);
  }, [linkedPage]);

  useEffect(() => {
    if (!hash || !query.data) return;
    const el = document.getElementById(target);
    if (el) {
      el.scrollIntoView?.({ block: 'start' });
      el.focus({ preventScroll: true });
    }
  }, [hash, target, query.data, bookPage, bookReady]);

  if (query.isPending) return <PageLoader />;
  if (query.isError) return <ErrorNote onRetry={() => void query.refetch()}>We could not load the policies.</ErrorNote>;
  const data = query.data;
  const wp = data.work_policy;
  return (
    <>
      <PageHeader
        title="Policies and holidays"
        intro={data.location ? `Rules for ${data.location.name}. HR keeps them up to date in HR settings.` : 'The employee handbook.'}
      />
      <nav aria-label="On this page" className="mb-6 flex flex-wrap gap-2 text-sm">
        {data.leave_types.length > 0 && (
          <a href="#leave-rules" className="rounded-full bg-white px-3 py-1.5 font-semibold text-primary-strong underline">
            Leave rules
          </a>
        )}
        {data.holidays.length > 0 && (
          <a href="#holidays" className="rounded-full bg-white px-3 py-1.5 font-semibold text-primary-strong underline">
            Holidays
          </a>
        )}
        <a href="#handbook" className="rounded-full bg-white px-3 py-1.5 font-semibold text-primary-strong underline">
          Handbook
        </a>
      </nav>

      {data.leave_types.length > 0 && (
        <section id="leave-rules" tabIndex={-1} className="mb-8 scroll-mt-20" aria-labelledby="leave-rules-heading">
          <h2 id="leave-rules-heading" className="mb-3 font-display text-xl font-semibold text-ink">
            Leave rules
          </h2>
          <ul className="grid gap-3 md:grid-cols-2">
            {data.leave_types.map((lt) => (
              <li key={lt.id} id={`leave-${lt.code}`} tabIndex={-1} className="glass scroll-mt-20 rounded-xl2 p-4">
                <h3 className="font-semibold text-ink">{lt.name}</h3>
                <p className="mt-1 text-sm text-ink-soft">{lt.summary}</p>
              </li>
            ))}
          </ul>
          {wp && (
            <p className="mt-3 text-sm text-ink-soft">
              General shift {wp.shift_start} to {wp.shift_end}, {wp.late_grace_minutes} minutes grace. Weekly off:{' '}
              {wp.weekly_off.map((d) => WEEKDAY_NAMES[d - 1]).join(' and ')}. Leave longer than {wp.hr_approval_over_days} days also needs
              HR. Requests waiting more than {wp.escalate_after_hours} hours go to the approver’s manager.
            </p>
          )}
        </section>
      )}

      {data.holidays.length > 0 && (
        <section id="holidays" tabIndex={-1} className="mb-8 scroll-mt-20" aria-labelledby="holidays-heading">
          <h2 id="holidays-heading" className="font-display text-xl font-semibold text-ink">
            Holidays
          </h2>
          <p className="mb-3 text-sm text-warning">
            Demo calendar: verify every date against the official government list before relying on it.
          </p>
          <ul className="glass divide-y divide-ink/10 rounded-xl2 px-4 text-sm">
            {data.holidays.map((h) => (
              <li key={h.id} className="flex justify-between gap-3 py-2">
                <span className="text-ink">
                  {h.name}
                  {h.regional && (
                    <span className="ml-2 rounded-full bg-primary-soft px-2 py-0.5 text-xs font-semibold text-primary-strong">State</span>
                  )}
                </span>
                <span className="shrink-0 text-ink-soft">{day(h.date)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section id="handbook" aria-labelledby="handbook-heading">
        <h2 id="handbook-heading" className="mb-3 font-display text-xl font-semibold text-ink">
          Handbook
        </h2>
        <p className="mb-4 text-sm text-ink-soft">One chapter per page. Swipe, use the arrow keys or the chapter buttons.</p>
        <div className="mx-auto max-w-3xl">
          <Suspense fallback={<div className="book-page skeleton min-h-[16rem]" aria-hidden="true" />}>
            <FlipBook
              label="Employee handbook"
              pages={pages}
              page={bookPage}
              onPageChange={setBookPage}
              onReady={() => setBookReady(true)}
            />
          </Suspense>
        </div>
      </section>
    </>
  );
}

/** Sections grouped by handbook chapter, in the order HR wrote them. */
function chapters(sections: Policies['handbook']): [string, Policies['handbook']][] {
  const out = new Map<string, Policies['handbook']>();
  for (const s of sections) {
    const key = s.chapter ?? '';
    out.set(key, [...(out.get(key) ?? []), s]);
  }
  return [...out.entries()];
}
