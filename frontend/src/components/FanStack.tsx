import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { motion, type PanInfo } from 'framer-motion';
import { useStill } from '@/lib/appearance';
import { Icon } from './Icon';

/** Sets the `inert` attribute (React 18 has no prop for it): hidden cards take no focus or clicks. */
export function Inert({
  on,
  className,
  style,
  children,
}: {
  on: boolean;
  className?: string;
  style?: React.CSSProperties;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (on) el.setAttribute('inert', '');
    else el.removeAttribute('inert');
  }, [on]);
  return (
    <div ref={ref} className={className} style={style} aria-hidden={on || undefined}>
      {children}
    </div>
  );
}

const pad = (n: number) => String(n).padStart(2, '0');

/**
 * A fanned, slightly tilted stack of cards (UI Part 2): "Top roles this week" and a recruiter's "Top
 * candidates". Drag or swipe the top card sideways, use the arrow buttons, or the Left and Right arrow keys
 * while the stack has focus. Only the top card is interactive; the rest are decoration. With "Reduce
 * motion" the fan stays still and cards swap without moving.
 */
export function FanStack<T>({
  items,
  label,
  itemLabel,
  getKey,
  renderCard,
  height = 'h-[18rem]',
}: {
  items: T[];
  /** The stack's accessible name, e.g. "Top roles this week". */
  label: string;
  /** "role" or "candidate", for the button names. */
  itemLabel: string;
  getKey: (item: T) => string;
  renderCard: (item: T, index: number) => ReactNode;
  height?: string;
}) {
  const still = useStill();
  const [rawTop, setTop] = useState(0);
  const [announce, setAnnounce] = useState('');
  const n = items.length;
  if (n === 0) return null;
  const top = rawTop % n;
  const go = (step: number) => {
    const next = (top + step + n) % n;
    setTop(next);
    setAnnounce(`${itemLabel[0].toUpperCase()}${itemLabel.slice(1)} ${next + 1} of ${n}`);
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      go(1);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      go(-1);
    }
  };
  const onDragEnd = (_: unknown, info: PanInfo) => {
    if (info.offset.x < -70 || info.velocity.x < -400) go(1);
    else if (info.offset.x > 70 || info.velocity.x > 400) go(-1);
  };
  const shown = Math.min(n, 4);
  return (
    <div role="group" aria-roledescription="card stack" aria-label={label} onKeyDown={onKey} className="relative">
      <div className={`relative mx-auto w-full max-w-md ${height}`}>
        {Array.from({ length: shown }, (_, depth) => {
          const index = (top + depth) % n;
          const item = items[index];
          const isTop = depth === 0;
          // Fan: each card further back is shifted, tilted the other way and a little smaller.
          const tilt = depth === 0 ? 0 : (depth % 2 ? 1 : -1) * (2.5 + depth * 1.5);
          return (
            <motion.div
              key={getKey(item)}
              // Room on the right for the fanned cards behind (3 × 14 px plus the tilt), so nothing overflows.
              className="absolute inset-y-0 left-0 right-12"
              style={{ zIndex: 10 - depth }}
              initial={false}
              animate={{ x: depth * 14, y: depth * 8, rotate: tilt, scale: 1 - depth * 0.04, opacity: depth > 2 ? 0 : 1 }}
              transition={still ? { duration: 0 } : { type: 'spring', stiffness: 260, damping: 26 }}
              drag={isTop && !still ? 'x' : false}
              dragConstraints={{ left: 0, right: 0 }}
              dragElastic={0.7}
              onDragEnd={isTop ? onDragEnd : undefined}
              whileDrag={{ rotate: -3, scale: 1.02 }}
            >
              <Inert on={!isTop} className={`h-full ${isTop ? 'cursor-grab active:cursor-grabbing' : ''}`}>
                <div className="sr-only">{isTop ? `${pad(index + 1)} of ${pad(n)}` : ''}</div>
                {renderCard(item, index)}
              </Inert>
            </motion.div>
          );
        })}
      </div>
      <div className="mt-5 flex items-center justify-center gap-3">
        <button
          type="button"
          className="icon-btn press flex h-11 w-11 items-center justify-center rounded-full"
          onClick={() => go(-1)}
          aria-label={`Previous ${itemLabel}`}
        >
          <Icon name="chevronLeft" />
        </button>
        <p className="min-w-[4.5rem] text-center font-display text-sm font-semibold tabular-nums text-ink">
          {pad(top + 1)} <span className="text-muted">/ {pad(n)}</span>
        </p>
        <button
          type="button"
          className="icon-btn press flex h-11 w-11 items-center justify-center rounded-full"
          onClick={() => go(1)}
          aria-label={`Next ${itemLabel}`}
        >
          <Icon name="chevronRight" />
        </button>
      </div>
      <p className="sr-only" role="status" aria-live="polite">
        {announce}
      </p>
    </div>
  );
}
