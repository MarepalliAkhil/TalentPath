import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { assistant } from '@/lib/brand';
import { useStill } from '@/lib/appearance';
import { openStory } from '@/lib/story';
import { VISITOR_TOUR, VISITOR_TOUR_EVENT } from '@/lib/tours';
import { HiraAvatar } from './HiraAvatar';
import { Button } from './ui';

function targetOf(key: string): HTMLElement | null {
  const el = document.querySelector<HTMLElement>(`[data-tour="${key}"]`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 ? el : null;
}

/**
 * UI Part 3: HIRA's short tour of the career site for visitors (no account, nothing stored on the
 * server). Started from "Take a quick tour" on the home page; ends with For recruiters and the story.
 * Keyboard: the arrow keys move, Escape closes.
 */
export function VisitorTour() {
  const navigate = useNavigate();
  const still = useStill();
  const [index, setIndex] = useState<number | null>(null);
  const [box, setBox] = useState<DOMRect | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const steps = VISITOR_TOUR;

  useEffect(() => {
    const start = () => setIndex(0);
    window.addEventListener(VISITOR_TOUR_EVENT, start);
    return () => window.removeEventListener(VISITOR_TOUR_EVENT, start);
  }, []);

  const step = index === null ? null : steps[index];
  const measure = useCallback(() => {
    const el = step ? targetOf(step.target) : null;
    if (el) el.scrollIntoView?.({ block: 'nearest', behavior: still ? 'auto' : 'smooth' });
    setBox(el ? el.getBoundingClientRect() : null);
  }, [step, still]);
  useLayoutEffect(() => {
    measure();
    if (index === null) return;
    window.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    return () => {
      window.removeEventListener('resize', measure);
      window.removeEventListener('scroll', measure, true);
    };
  }, [measure, index]);
  useEffect(() => {
    if (index !== null) card.current?.focus();
  }, [index]);

  if (index === null || !step) return null;
  const last = index === steps.length - 1;
  const close = () => setIndex(null);
  return (
    <>
      {box && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed z-[55] rounded-lg ring-4 ring-accent ring-offset-2 motion-safe:transition-all"
          style={{ top: box.top - 4, left: box.left - 4, width: box.width + 8, height: box.height + 8 }}
        />
      )}
      <div
        ref={card}
        role="dialog"
        aria-modal="false"
        aria-labelledby="visitor-tour-title"
        aria-describedby="visitor-tour-text"
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key === 'Escape') close();
          if (e.key === 'ArrowRight' && !last) setIndex(index + 1);
          if (e.key === 'ArrowLeft' && index > 0) setIndex(index - 1);
        }}
        className="glass-strong fixed inset-x-0 bottom-0 z-[60] rounded-t-xl2 p-4 shadow-lift focus:outline-none sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[23rem] sm:rounded-xl2"
      >
        <div className="flex items-start gap-3">
          <HiraAvatar pose={last ? 'celebrate' : box ? 'point-right' : 'explain'} size={56} float={!still} priority />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">
              Step {index + 1} of {steps.length} · {assistant.name}
            </p>
            <h2 id="visitor-tour-title" className="font-display text-lg font-semibold text-ink">
              {step.title}
            </h2>
            <p id="visitor-tour-text" className="text-sm text-ink-soft">
              {step.text}
            </p>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" className="min-h-10 px-3" onClick={close}>
            Skip tour
          </Button>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" className="min-h-10 px-3" onClick={() => setIndex(index - 1)} disabled={index === 0}>
              Back
            </Button>
            {step.action === 'open-recruiters' && (
              <Button
                variant="secondary"
                className="min-h-10 px-3"
                onClick={() => {
                  close();
                  navigate('/for-recruiters');
                }}
              >
                Open it now
              </Button>
            )}
            {step.action === 'watch-story' && (
              <Button
                variant="secondary"
                className="min-h-10 px-3"
                onClick={() => {
                  close();
                  openStory();
                }}
              >
                Watch the story
              </Button>
            )}
            <Button className="min-h-10 px-3" onClick={() => (last ? close() : setIndex(index + 1))}>
              {last ? 'Finish tour' : 'Next'}
            </Button>
          </div>
        </div>
      </div>
    </>
  );
}
