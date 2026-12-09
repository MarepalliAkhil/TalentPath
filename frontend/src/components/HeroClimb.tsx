import { animate, motion, useMotionValue, useMotionValueEvent, useScroll, useTransform, type MotionValue } from 'framer-motion';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import data from '@/data/hero-milestones.json';
import { useStill } from '@/lib/appearance';
import { heroLayered, heroSources, PORTRAIT_QUERY, type HeroLayer } from '@/lib/images';
import type { IconName } from '@/lib/nav';
import { Icon } from './Icon';
import { Reveal } from './motion';

/*
 * "Climb to your career peak" (docs/DESIGN.md). Layers, back to front: sky, soft clouds, the floating
 * mountain (bobbing slowly), a front cloud over its base, the milestones and the climber. The milestone
 * positions live in src/data/hero-milestones.json as percentages of the mountain image. On first view the
 * climber walks the stairway through every milestone to the flag (about 6 s), lighting each marker; with
 * "Reduce motion" she is at the summit and every marker is lit. Transform and opacity only.
 */

export interface Milestone {
  name: string;
  line: string;
  icon: string;
  x: number;
  y: number;
}

export const MILESTONES = data.steps as Milestone[];
const SUMMIT = data.summit;
const POINTS = [...MILESTONES.map((m) => ({ x: m.x, y: m.y })), SUMMIT];
const SEGMENTS = POINTS.length - 1;

/** A point on a smooth (Catmull-Rom) path through the milestones, for progress 0..1. */
// eslint-disable-next-line react-refresh/only-export-components -- tested on its own
export function pointAt(progress: number) {
  const t = Math.min(1, Math.max(0, progress)) * SEGMENTS;
  const i = Math.min(SEGMENTS - 1, Math.floor(t));
  const u = t - i;
  const p0 = POINTS[Math.max(0, i - 1)];
  const p1 = POINTS[i];
  const p2 = POINTS[i + 1];
  const p3 = POINTS[Math.min(POINTS.length - 1, i + 2)];
  const at = (a: number, b: number, c: number, d: number) =>
    0.5 * (2 * b + (-a + c) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (-a + 3 * b - 3 * c + d) * u * u * u);
  return { x: at(p0.x, p1.x, p2.x, p3.x), y: at(p0.y, p1.y, p2.y, p3.y), segment: i, within: u };
}

/** How many markers a climber at this progress has passed (marker i lights when she reaches it). */
// eslint-disable-next-line react-refresh/only-export-components -- tested on its own
export function reachedAt(progress: number) {
  return Math.min(MILESTONES.length, Math.floor(progress * SEGMENTS + 1e-6) + 1);
}

/** An image layer that hides itself when its file is missing (the gradient shows instead). */
function Layer({
  name,
  portrait,
  className,
  sizes,
  eager = false,
  onMissing,
}: {
  name: HeroLayer;
  portrait?: HeroLayer;
  className: string;
  sizes: string;
  eager?: boolean;
  onMissing?: () => void;
}) {
  const [missing, setMissing] = useState(false);
  if (missing) return null;
  const wide = heroSources(name);
  const tall = portrait ? heroSources(portrait) : null;
  return (
    <picture>
      {tall && <source media={PORTRAIT_QUERY} srcSet={tall.srcSet ?? tall.src} sizes={sizes} />}
      <img
        src={wide.src}
        srcSet={wide.srcSet}
        sizes={sizes}
        alt=""
        aria-hidden="true"
        decoding="async"
        draggable={false}
        loading={eager ? 'eager' : 'lazy'}
        {...{ fetchpriority: eager ? 'high' : 'auto' }}
        className={className}
        onError={() => {
          setMissing(true);
          onMissing?.();
        }}
      />
    </picture>
  );
}

/** Soft white clouds drawn in CSS (no file, no animation). */
function Clouds({ className }: { className: string }) {
  return <div aria-hidden="true" className={`hero-clouds pointer-events-none absolute ${className}`} />;
}

function Marker({
  step,
  index,
  lit,
  open,
  compact,
  onOpen,
  onClose,
}: {
  step: Milestone;
  index: number;
  lit: boolean;
  open: boolean;
  compact: boolean;
  onOpen: () => void;
  onClose: () => void;
}) {
  const tipId = useId();
  // Tooltips open to the side with more room (below the marker on phones), so they stay inside the hero.
  const side = compact
    ? 'left-1/2 top-full mt-2 w-44 -translate-x-1/2'
    : `top-1/2 w-52 -translate-y-1/2 sm:w-60 ${step.x > 50 ? 'right-full mr-3' : 'left-full ml-3'}`;
  return (
    <div className="absolute" style={{ left: `${step.x}%`, top: `${step.y}%`, zIndex: open ? 30 : 20 }}>
      <button
        type="button"
        aria-label={`Step ${index + 1}: ${step.name}${lit ? ' (reached)' : ''}`}
        aria-describedby={open ? tipId : undefined}
        onMouseEnter={onOpen}
        onMouseLeave={onClose}
        onFocus={onOpen}
        onBlur={onClose}
        onClick={() => (open ? onClose() : onOpen())}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onClose();
        }}
        className={`milestone -translate-x-1/2 -translate-y-1/2 ${compact ? 'h-7 w-7 text-xs' : 'h-9 w-9 text-sm'} ${lit ? 'is-lit' : ''}`}
      >
        <span aria-hidden="true">{index + 1}</span>
        {lit && <span aria-hidden="true" className="milestone-ring" />}
      </button>
      {open && (
        <div id={tipId} role="tooltip" className={`glass-strong absolute rounded-xl p-3 text-left text-sm shadow-lift ${side}`}>
          <p className="font-display font-semibold text-ink">
            {index + 1}. {step.name}
          </p>
          <p className="mt-0.5 text-ink-soft">{step.line}</p>
        </div>
      )}
    </div>
  );
}

/** The climber: walks the path, switching walk and reach poses, and ends beside the flag. */
function Climber({ progress, width }: { progress: MotionValue<number>; width: number }) {
  const [pose, setPose] = useState<'walk' | 'reach' | 'summit'>(() => (progress.get() >= 1 ? 'summit' : 'walk'));
  const [left, setLeft] = useState(false);
  const x = useTransform(progress, (p) => `${pointAt(p).x}%`);
  const y = useTransform(progress, (p) => `${pointAt(p).y}%`);
  useMotionValueEvent(progress, 'change', (p) => {
    if (p >= 1) return setPose('summit');
    const { segment, within } = pointAt(p);
    setPose(within < 0.5 ? 'walk' : 'reach');
    setLeft(POINTS[segment + 1].x < POINTS[segment].x);
  });
  const file: HeroLayer = pose === 'summit' ? 'climber-summit' : pose === 'reach' ? 'climber-reach' : 'climber-walk';
  const src = heroSources(file);
  return (
    <motion.div aria-hidden="true" className="pointer-events-none absolute inset-0 z-10" style={{ x, y }}>
      <img
        src={src.src}
        srcSet={src.srcSet}
        sizes={`${Math.round(width * 6)}px`}
        alt=""
        draggable={false}
        decoding="async"
        className="absolute left-0 top-0 h-auto max-w-none drop-shadow-[0_6px_10px_rgb(6_24_36/0.35)]"
        style={{
          width: `${width}%`,
          transform: `translate(-50%, -88%)${left && pose !== 'summit' ? ' scaleX(-1)' : ''}`,
        }}
      />
      {pose === 'summit' && (
        // A small lime sparkle by the flag (the flag is up and to the right of the summit point).
        <svg
          viewBox="0 0 24 24"
          className="absolute h-6 w-6 animate-sparkle text-lime drop-shadow-[0_0_6px_rgb(185_241_47/0.9)]"
          style={{ left: '4%', top: '-15%' }}
          aria-hidden="true"
        >
          <path d="M12 2l2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z" fill="currentColor" />
        </svg>
      )}
    </motion.div>
  );
}

/** The mountain with its markers and climber; everything inside shares the image's coordinates. */
function Mountain({ compact, onMissing, overlay }: { compact: boolean; onMissing: () => void; overlay?: (compact: boolean) => ReactNode }) {
  const still = useStill();
  const progress = useMotionValue(still ? 1 : 0);
  const [reached, setReached] = useState(still ? MILESTONES.length : 0);
  const [open, setOpen] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const started = useRef(false);

  useMotionValueEvent(progress, 'change', (p) => setReached(p >= 1 ? MILESTONES.length : reachedAt(p)));

  // Start the climb the first time the mountain is on screen.
  useEffect(() => {
    if (still) {
      progress.set(1);
      setReached(MILESTONES.length);
      return;
    }
    const el = box.current;
    if (!el || started.current) return;
    const run = () => {
      if (started.current) return;
      started.current = true;
      animate(progress, 1, { duration: data.durationSeconds, ease: 'linear' });
    };
    if (typeof IntersectionObserver === 'undefined') return run();
    const observer = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && run(), { threshold: 0.3 });
    observer.observe(el);
    return () => observer.disconnect();
  }, [still, progress]);

  return (
    <div ref={box} className={`relative aspect-square w-full ${still ? '' : 'animate-bob'}`}>
      <Layer
        name="hero-mountain"
        className="absolute inset-0 h-full w-full select-none object-contain"
        sizes="(min-width: 768px) 46vw, 92vw"
        eager
        onMissing={onMissing}
      />
      <Clouds className="hero-clouds-front bottom-[8%] left-[-6%] right-[-6%] h-[30%]" />
      {overlay?.(compact)}
      {MILESTONES.map((step, i) => (
        <Marker
          key={step.name}
          step={step}
          index={i}
          lit={i < reached}
          compact={compact}
          open={open === i}
          onOpen={() => setOpen(i)}
          onClose={() => setOpen((v) => (v === i ? null : v))}
        />
      ))}
      <Climber progress={progress} width={data.climberWidth} />
    </div>
  );
}

export function HeroClimb({
  children,
  search,
  features,
  after,
  overlay,
  featured,
}: {
  children: ReactNode;
  search?: ReactNode;
  features: ReactNode;
  after?: ReactNode;
  /** Drawn inside the mountain's box, in its coordinates (UI Part 2: the skill chips). */
  overlay?: (compact: boolean) => ReactNode;
  /** A card under the mountain (UI Part 2: the featured role switcher). */
  featured?: ReactNode;
}) {
  const still = useStill();
  const [layered, setLayered] = useState(heroLayered);
  const { scrollY } = useScroll();
  // Gentle parallax: the far layers move less than the near ones (transform only).
  const skyY = useTransform(scrollY, [0, 800], [0, still ? 0 : 80]);
  const cloudY = useTransform(scrollY, [0, 800], [0, still ? 0 : 40]);
  const mountainY = useTransform(scrollY, [0, 800], [0, still ? 0 : -40]);

  return (
    <section aria-labelledby="hero-heading" className="hero relative isolate -mt-[5.25rem] overflow-hidden pb-6 pt-[6.5rem] md:pb-8">
      <div aria-hidden="true" className="hero-sky absolute inset-0 -z-10">
        <motion.div className="hero-sky-photo absolute inset-[-6%_0_-10%_0]" style={{ y: skyY }}>
          {layered ? (
            <Layer name="hero-sky" portrait="hero-sky-mobile" className="h-full w-full object-cover" sizes="100vw" eager />
          ) : (
            <Layer name="hero-full" className="h-full w-full object-cover object-right" sizes="100vw" eager />
          )}
        </motion.div>
        <motion.div className="absolute inset-0" style={{ y: cloudY }}>
          <Clouds className="hero-clouds-back left-[30%] right-[-10%] top-[14%] h-[40%]" />
        </motion.div>
        <div className="hero-scrim absolute inset-0" />
      </div>

      {/* Phones: words and buttons, the mountain, the step list, then the search. Desktop: two columns. */}
      <div className="mx-auto grid w-full max-w-6xl gap-6 px-4 sm:px-6 md:grid-cols-2 md:items-center md:gap-x-4 md:gap-y-6">
        <div className="relative z-10 md:col-start-1 md:row-start-1 md:self-end">{children}</div>
        {layered && (
          <motion.div
            style={{ y: mountainY }}
            className="relative order-2 mx-auto w-full max-w-[26rem] md:order-none md:col-start-2 md:row-span-2 md:row-start-1 md:max-w-[36rem]"
          >
            <MountainBox onMissing={() => setLayered(false)} overlay={overlay} />
            {featured && <div className="relative z-20 mx-2 -mt-12 sm:mx-6 md:-mt-16">{featured}</div>}
          </motion.div>
        )}
        {!layered && featured && <div className="order-2 md:col-start-2 md:row-span-2 md:row-start-1 md:self-center">{featured}</div>}
        {after && <div className="order-3 min-w-0 md:hidden">{after}</div>}
        {search && <div className="relative z-10 order-4 md:order-none md:col-start-1 md:row-start-2 md:self-start">{search}</div>}
      </div>
      <div className="mx-auto mt-6 w-full max-w-6xl px-4 sm:px-6 md:mt-8">{features}</div>
    </section>
  );
}

/** Compact markers on phones (below 768 px). */
function MountainBox({ onMissing, overlay }: { onMissing: () => void; overlay?: (compact: boolean) => ReactNode }) {
  const [compact, setCompact] = useState(() => typeof window !== 'undefined' && window.innerWidth < 768);
  useEffect(() => {
    const mq = window.matchMedia?.('(max-width: 767px)');
    if (!mq) return;
    const on = () => setCompact(mq.matches);
    on();
    mq.addEventListener?.('change', on);
    return () => mq.removeEventListener?.('change', on);
  }, []);
  return <Mountain compact={compact} onMissing={onMissing} overlay={overlay} />;
}

/** The steps as a list: under the mountain on phones (horizontal), and for screen readers. */
export function StepStrip() {
  return (
    // Focusable, so keyboard users can scroll the strip sideways on a phone.
    <ol
      tabIndex={0}
      aria-label="The steps of your journey"
      className="hero-steps flex snap-x gap-2 overflow-x-auto rounded-xl pb-2 focus-visible:ring-2 focus-visible:ring-primary"
    >
      {MILESTONES.map((step, i) => (
        <li key={step.name} className="glass-subtle flex shrink-0 snap-start items-center gap-2 rounded-full px-3 py-1.5 text-sm text-ink">
          <span
            className="flex h-6 w-6 items-center justify-center rounded-full bg-lime text-xs font-bold text-midnight"
            aria-hidden="true"
          >
            {i + 1}
          </span>
          {step.name}
        </li>
      ))}
    </ol>
  );
}

/** "How it works": the same eight steps as a timeline (horizontal on desktop, vertical on phones). */
export function HowItWorks() {
  return (
    <ol className="timeline relative grid gap-4 lg:grid-cols-8 lg:gap-3">
      {MILESTONES.map((step, i) => (
        <Reveal as="li" key={step.name} index={i} className="relative flex gap-3 lg:flex-col lg:items-center lg:text-center">
          <span className="timeline-node relative z-[1] flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-lime text-midnight shadow-glow-lime">
            <Icon name={step.icon as IconName} className="h-5 w-5" />
          </span>
          <span className="glass block rounded-xl2 p-3 lg:w-full">
            <span className="block font-display text-sm font-semibold text-ink">
              <span className="sr-only">Step {i + 1}: </span>
              {step.name}
            </span>
            <span className="mt-1 block text-sm text-ink-soft">{step.line}</span>
          </span>
        </Reveal>
      ))}
    </ol>
  );
}
