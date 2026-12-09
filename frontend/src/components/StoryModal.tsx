import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { brand } from '@/lib/brand';
import { STORY_OPEN_EVENT, STORY_SECONDS } from '@/lib/story';
import { Icon } from './Icon';

// The film (and framer-motion's scene code) loads only when someone opens it.
const StoryFilm = lazy(() => import('./StoryFilm').then((m) => ({ default: m.StoryFilm })));

/**
 * UI Part 3: the full-screen story, opened by `openStory()` (home hero, For recruiters, the visitor
 * tour). A modal dialog: focus moves to Close, Tab stays inside, Escape closes, focus goes back.
 */
export function StoryModal() {
  const [open, setOpen] = useState(false);
  const opener = useRef<Element | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const show = () => {
      opener.current = document.activeElement;
      setOpen(true);
    };
    window.addEventListener(STORY_OPEN_EVENT, show);
    return () => window.removeEventListener(STORY_OPEN_EVENT, show);
  }, []);

  useEffect(() => {
    if (!open) return;
    closeButton.current?.focus();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
      }
      if (e.key === 'Tab' && panel.current) {
        const items = [...panel.current.querySelectorAll<HTMLElement>('button:not([disabled]), a[href]')];
        if (!items.length) return;
        const first = items[0];
        const lastItem = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          lastItem.focus();
        } else if (!e.shiftKey && document.activeElement === lastItem) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = previous;
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div
      ref={panel}
      role="dialog"
      aria-modal="true"
      aria-label={`The ${brand.name} story`}
      className="story-panel fixed inset-0 z-[70] flex flex-col sm:p-6"
    >
      <div className="flex items-center justify-between gap-3 px-3 py-2 sm:px-0 sm:pb-3 sm:pt-0">
        <p className="font-display text-lg font-semibold">
          The story <span className="story-muted text-sm font-normal">({STORY_SECONDS} s, no sound)</span>
        </p>
        <button
          ref={closeButton}
          type="button"
          onClick={() => setOpen(false)}
          className="story-ctl inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-sm font-semibold"
        >
          <Icon name="close" className="h-4 w-4" /> Close
        </button>
      </div>
      <div className="mx-auto flex min-h-0 w-full max-w-6xl flex-1 flex-col">
        <Suspense fallback={<p className="p-6 story-muted">Loading the story…</p>}>
          <StoryFilm mode="modal" onClose={() => setOpen(false)} />
        </Suspense>
      </div>
    </div>
  );
}
