import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useStill } from '@/lib/appearance';
import { useMediaQuery } from '@/lib/hooks';
import { Inert } from './FanStack';
import { Icon } from './Icon';

/*
 * Flip-book (UI Part 2): a custom CSS 3D page turn, no library. Every page stays in the DOM (so links to
 * #anchors inside the book still work); only the current one is visible. Turning a page lays a "leaf"
 * with the old page's text over the new page and rotates it around the spine (transform only).
 * Swipe, the Left and Right arrow keys (while the book has focus) and the buttons all turn pages.
 * With "Reduce motion", or on screens narrower than 360 px, it is a plain paginated reader.
 */

export interface BookSection {
  /** An anchor id (the handbook's section slug); left out of the turning leaf's copy. */
  id?: string;
  title?: string;
  body: string;
  badge?: string;
}

export interface BookPage {
  key: string;
  /** Shown above the heading, e.g. "Chapter 2". */
  kicker?: string;
  heading: string;
  sections: BookSection[];
}

function PageBody({ page, headingLevel, live }: { page: BookPage; headingLevel: 'h3' | 'h4'; live: boolean }) {
  const Heading = headingLevel;
  const Sub = headingLevel === 'h3' ? 'h4' : 'h5';
  return (
    <>
      {page.kicker && <p className="text-xs font-semibold uppercase tracking-[0.14em] text-primary-strong">{page.kicker}</p>}
      <Heading className="mt-1 font-display text-xl font-semibold text-ink sm:text-2xl">{page.heading}</Heading>
      <div className="mt-4 space-y-4">
        {page.sections.map((s, i) => (
          <article key={s.id ?? i} id={live ? s.id : undefined} tabIndex={live && s.id ? -1 : undefined} className="scroll-mt-24">
            {s.title && (
              <Sub className="font-semibold text-ink">
                {s.title}
                {s.badge && <span className="ml-2 rounded-full bg-warning/15 px-2 py-0.5 text-xs font-semibold text-ink">{s.badge}</span>}
              </Sub>
            )}
            <p className="mt-1 text-[15px] leading-relaxed text-ink-soft">{s.body}</p>
          </article>
        ))}
      </div>
    </>
  );
}

export function FlipBook({
  label,
  pages,
  page: controlled,
  onPageChange,
  headingLevel = 'h3',
  onReady,
}: {
  label: string;
  pages: BookPage[];
  /** Open the book at this page (for example the page that holds a linked section). */
  page?: number;
  onPageChange?: (page: number) => void;
  headingLevel?: 'h3' | 'h4';
  /** Called once the book is on the page (it is loaded lazily; links to a section focus it then). */
  onReady?: () => void;
}) {
  const still = useStill();
  const roomy = useMediaQuery('(min-width: 360px)');
  const plain = still || !roomy;
  const [page, setPage] = useState(controlled ?? 0);
  const [leaf, setLeaf] = useState<{ from: number; dir: 1 | -1; n: number } | null>(null);
  const [announce, setAnnounce] = useState('');
  const start = useRef<number | null>(null);
  const statusId = useId();
  const total = pages.length;

  useEffect(() => {
    if (controlled !== undefined && controlled !== page) setPage(Math.max(0, Math.min(total - 1, controlled)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [controlled]);

  const ready = useRef(onReady);
  useEffect(() => ready.current?.(), []);

  const go = (to: number) => {
    if (to < 0 || to >= total || to === page) return;
    if (!plain) setLeaf({ from: page, dir: to > page ? 1 : -1, n: Date.now() });
    setPage(to);
    setAnnounce(`Page ${to + 1} of ${total}: ${pages[to].heading}`);
    onPageChange?.(to);
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      go(page + 1);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      go(page - 1);
    }
  };
  const onDown = (e: PointerEvent) => {
    start.current = e.clientX;
  };
  const onUp = (e: PointerEvent) => {
    if (start.current === null) return;
    const dx = e.clientX - start.current;
    start.current = null;
    if (dx < -50) go(page + 1);
    else if (dx > 50) go(page - 1);
  };
  if (total === 0) return null;

  return (
    <div role="group" aria-roledescription="book" aria-label={label} className="book">
      <div
        className="relative grid touch-pan-y select-text focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        tabIndex={0}
        aria-describedby={statusId}
        onKeyDown={onKey}
        onPointerDown={onDown}
        onPointerUp={onUp}
      >
        {pages.map((p, i) => (
          // Every page shares one grid cell, so the book is as tall as its longest page: no layout shift.
          <Inert key={p.key} on={i !== page} className={`book-page [grid-area:1/1] ${i === page ? '' : 'invisible'}`}>
            {plain && i === page && !still ? (
              <motion.div key={page} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.2 }}>
                <PageBody page={p} headingLevel={headingLevel} live />
              </motion.div>
            ) : (
              <PageBody page={p} headingLevel={headingLevel} live />
            )}
            <p className="mt-6 text-right text-xs tabular-nums text-muted" aria-hidden="true">
              {i + 1} / {total}
            </p>
          </Inert>
        ))}
        <AnimatePresence>
          {leaf && (
            <motion.div
              key={leaf.n}
              aria-hidden="true"
              className="book-page book-leaf pointer-events-none [grid-area:1/1]"
              style={{ transformOrigin: leaf.dir === 1 ? 'left center' : 'right center' }}
              initial={{ rotateY: 0, opacity: 1 }}
              animate={{ rotateY: leaf.dir === 1 ? -178 : 178, opacity: [1, 1, 0.6] }}
              transition={{ duration: 0.6, ease: [0.3, 0.6, 0.2, 1] }}
              onAnimationComplete={() => setLeaf(null)}
            >
              <PageBody page={pages[leaf.from]} headingLevel={headingLevel} live={false} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
        <button
          type="button"
          className="icon-btn press flex h-11 w-11 items-center justify-center rounded-full disabled:opacity-40"
          onClick={() => go(page - 1)}
          disabled={page === 0}
          aria-label="Previous page"
        >
          <Icon name="chevronLeft" />
        </button>
        <p id={statusId} className="min-w-[7rem] text-center text-sm font-semibold tabular-nums text-ink">
          Page {page + 1} of {total}
        </p>
        <button
          type="button"
          className="icon-btn press flex h-11 w-11 items-center justify-center rounded-full disabled:opacity-40"
          onClick={() => go(page + 1)}
          disabled={page === total - 1}
          aria-label="Next page"
        >
          <Icon name="chevronRight" />
        </button>
      </div>
      <nav aria-label={`${label}: chapters`} className="mt-3 flex flex-wrap justify-center gap-1.5">
        {pages.map((p, i) => (
          <button
            key={p.key}
            type="button"
            onClick={() => go(i)}
            aria-current={i === page ? 'page' : undefined}
            className={`min-h-9 rounded-full px-3 text-xs font-semibold ${i === page ? 'bg-lime text-midnight' : 'glass-pill text-ink-soft hover:text-ink'}`}
          >
            {p.heading}
          </button>
        ))}
      </nav>
      <p className="sr-only" role="status" aria-live="polite">
        {announce}
      </p>
    </div>
  );
}
