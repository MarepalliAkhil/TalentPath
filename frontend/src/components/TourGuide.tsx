import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { assistant } from '@/lib/brand';
import { useMediaQuery } from '@/lib/hooks';
import { TOUR_START_EVENT, tourFor } from '@/lib/tours';
import { HiraAvatar } from './HiraAvatar';
import { Button } from './ui';

interface TourState {
  role: string;
  status: string;
  step: number;
  offer: boolean;
}

function targetOf(key: string): HTMLElement | null {
  const el = document.querySelector<HTMLElement>(`[data-tour="${key}"]`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 ? el : null;
}

function automatedWithoutOptIn(): boolean {
  try {
    return Boolean(navigator.webdriver) && window.sessionStorage.getItem('hira-tour-auto') !== '1';
  } catch {
    return false;
  }
}

/** HIRA's guided tour on a person's first login in a role (Prompt 4): skippable, keyboard friendly,
 * a bottom sheet on phones, and stored on the server so it is offered once. */
export function TourGuide() {
  const { user } = useAuth();
  const client = useQueryClient();
  const navigate = useNavigate();
  const reduced = useMediaQuery('(prefers-reduced-motion: reduce)');
  const state = useQuery({
    queryKey: ['tour'],
    queryFn: () => api<TourState>('/tour'),
    enabled: Boolean(user),
    retry: false,
    staleTime: Infinity,
  });
  const steps = tourFor(user?.role ?? '');
  // -1: the welcome card; 0..n-1: steps; null: closed.
  const [index, setIndex] = useState<number | null>(null);
  const [typing, setTyping] = useState(false);
  const [box, setBox] = useState<DOMRect | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const save = useMutation({
    mutationFn: (body: { action: string; step?: number }) => api<TourState>('/tour', { method: 'POST', body }),
    onSuccess: (data) => client.setQueryData(['tour'], data),
  });

  // Offer the tour once, when no other dialog (such as HIRA's briefing) is open. Automated browsers
  // (end-to-end tests) are not offered it unless the test asks, so it never covers other tests' clicks.
  useEffect(() => {
    if (!state.data?.offer || index !== null || !steps.length || automatedWithoutOptIn()) return;
    const timer = window.setInterval(() => {
      if (!document.querySelector('[aria-modal="true"]')) {
        setIndex(-1);
        window.clearInterval(timer);
      }
    }, 400);
    return () => window.clearInterval(timer);
  }, [state.data?.offer, index, steps.length]);

  // "Take the tour again" from the profile menu.
  useEffect(() => {
    const start = () => {
      save.mutate({ action: 'restart' });
      setIndex(0);
    };
    window.addEventListener(TOUR_START_EVENT, start);
    return () => window.removeEventListener(TOUR_START_EVENT, start);
  }, [save]);

  // Typing dots, then the message (no delay with reduced motion).
  useEffect(() => {
    if (index === null) return;
    if (reduced) {
      setTyping(false);
      return;
    }
    setTyping(true);
    const timer = window.setTimeout(() => setTyping(false), 450);
    return () => window.clearTimeout(timer);
  }, [index, reduced]);

  const step = index !== null && index >= 0 ? steps[index] : null;
  const measure = useCallback(() => {
    const el = step ? targetOf(step.target) : null;
    if (el) el.scrollIntoView?.({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
    setBox(el ? el.getBoundingClientRect() : null);
  }, [step, reduced]);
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

  // Focus the card on every step so screen readers and keyboards follow along.
  useEffect(() => {
    if (index !== null) card.current?.focus();
  }, [index]);

  if (!user || index === null || !steps.length) return null;
  const last = index === steps.length - 1;
  const finish = (action: 'complete' | 'skip') => {
    save.mutate({ action, step: Math.max(0, index) });
    setIndex(null);
  };
  const titleId = 'hira-tour-title';
  const message = step
    ? `${step.text}${box || !step.where ? '' : ` ${step.where}`}`
    : `Hi ${user.full_name.split(' ')[0]}, I’m ${assistant.name}. Want a quick tour of your screens? It takes about a minute, ${steps.length} steps.`;

  return (
    <>
      {box && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed z-[55] rounded-lg ring-4 ring-accent ring-offset-2 motion-safe:transition-all"
          style={{ top: box.top - 4, left: box.left - 4, width: box.width + 8, height: box.height + 8 }}
          data-testid="tour-highlight"
        />
      )}
      <div
        ref={card}
        role="dialog"
        aria-modal="false"
        aria-labelledby={titleId}
        aria-describedby="hira-tour-text"
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key === 'Escape') finish('skip');
          if (e.key === 'ArrowRight' && step) {
            if (last) finish('complete');
            else setIndex(index + 1);
          }
          if (e.key === 'ArrowLeft' && index > 0) setIndex(index - 1);
        }}
        className="glass-strong fixed inset-x-0 bottom-0 z-[60] rounded-t-xl2 p-4 shadow-lift focus:outline-none sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[22rem] sm:rounded-xl2"
      >
        <div className="flex items-start gap-3">
          {/* Poses: welcome to start, pointing at a highlighted part, explaining otherwise, handing over at the end. */}
          <HiraAvatar pose={!step ? 'welcome' : last ? 'handover' : box ? 'point-right' : 'explain'} size={56} float priority />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">
              {step ? `Step ${index + 1} of ${steps.length}` : `${assistant.name}, your guide`}
            </p>
            <h2 id={titleId} className="font-display text-lg font-semibold text-ink">
              {step ? step.title : 'Welcome'}
            </h2>
            <div id="hira-tour-text" aria-live="polite" className="min-h-12">
              {typing ? (
                <p className="flex gap-1 py-2">
                  <span className="sr-only">{assistant.name} is typing</span>
                  {[0, 1, 2].map((n) => (
                    <span
                      key={n}
                      className="h-2 w-2 rounded-full bg-muted motion-safe:animate-pulse"
                      style={{ animationDelay: `${n * 150}ms` }}
                    />
                  ))}
                </p>
              ) : (
                <p className="text-sm text-ink-soft">{message}</p>
              )}
            </div>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <Button variant="ghost" className="min-h-10 px-3" onClick={() => finish('skip')}>
            Skip tour
          </Button>
          <div className="flex flex-wrap justify-end gap-2">
            {step && (
              <Button variant="secondary" className="min-h-10 px-3" onClick={() => setIndex(index - 1)} disabled={index === 0}>
                Back
              </Button>
            )}
            {step?.action === 'open-recruiters' && (
              <Button
                variant="secondary"
                className="min-h-10 px-3"
                onClick={() => {
                  finish('complete');
                  navigate('/for-recruiters');
                }}
              >
                Open it now
              </Button>
            )}
            {step ? (
              <Button className="min-h-10 px-3" onClick={() => (last ? finish('complete') : setIndex(index + 1))}>
                {last ? 'Finish tour' : 'Next'}
              </Button>
            ) : (
              <Button className="min-h-10 px-3" onClick={() => setIndex(0)}>
                Start the tour
              </Button>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
