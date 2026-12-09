import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useStill } from '@/lib/appearance';
import {
  FALLBACK_GRADIENT,
  SCENES,
  SCENE_MS,
  STORY_SECONDS,
  preloadScene,
  sceneSources,
  type CardSpot,
  type StoryScene,
} from '@/lib/story';
import { Icon } from './Icon';

const TICK = 100;

/**
 * UI Part 3: the story player. `modal` is the full-screen film (opened by "Watch the story"); `inline` is
 * the muted version at the top of For recruiters, which plays only while it is on screen and the tab is
 * visible. Controls: Play/Pause, Previous, Next, Replay, Skip, the step bar, and the keyboard (Space or K,
 * the arrow keys, Home). With "Reduce motion" it is a slideshow: no pan, zoom or slide-ins, and it never
 * starts by itself. There is no sound.
 */
export function StoryFilm({ mode, onClose }: { mode: 'modal' | 'inline'; onClose?: () => void }) {
  const still = useStill();
  const [index, setIndex] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [playing, setPlaying] = useState(mode === 'modal' && !still);
  const [ended, setEnded] = useState(false);
  // Inline: whether it is on screen, and whether the person paused it (then it never resumes by itself).
  const [visible, setVisible] = useState(false);
  const userPaused = useRef(false);
  const frame = useRef<HTMLDivElement>(null);
  const scene = SCENES[index];
  const last = index === SCENES.length - 1;

  const go = useCallback((next: number) => {
    setIndex(Math.max(0, Math.min(SCENES.length - 1, next)));
    setElapsed(0);
    setEnded(false);
  }, []);

  // Preload the current and next scenes; the others load when they come up.
  useEffect(() => {
    preloadScene(index);
    preloadScene(index + 1);
  }, [index]);

  // The clock.
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setElapsed((ms) => ms + TICK);
    }, TICK);
    return () => window.clearInterval(timer);
  }, [playing]);
  useEffect(() => {
    if (elapsed < SCENE_MS) return;
    if (!last) {
      go(index + 1);
      return;
    }
    if (mode === 'inline') {
      go(0); // the muted inline film loops
      return;
    }
    setPlaying(false);
    setEnded(true);
    setElapsed(SCENE_MS);
  }, [elapsed, last, index, go, mode]);

  // Inline: play while on screen and the tab is visible; pause otherwise.
  useEffect(() => {
    if (mode !== 'inline' || typeof IntersectionObserver === 'undefined' || !frame.current) return;
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting && entry.intersectionRatio >= 0.5), {
      threshold: [0, 0.5, 1],
    });
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, [mode]);
  useEffect(() => {
    if (mode !== 'inline') return;
    const sync = () => setPlaying(visible && !document.hidden && !still && !userPaused.current);
    sync();
    document.addEventListener('visibilitychange', sync);
    return () => document.removeEventListener('visibilitychange', sync);
  }, [mode, visible, still]);

  const play = () => {
    userPaused.current = false;
    if (ended) go(0);
    setPlaying(true);
  };
  const pause = () => {
    userPaused.current = true;
    setPlaying(false);
  };
  const replay = () => {
    userPaused.current = false;
    go(0);
    setPlaying(true);
  };
  const skip = () => {
    if (mode === 'modal') onClose?.();
    else {
      pause();
      go(SCENES.length - 1);
    }
  };

  const onKey = (e: ReactKeyboardEvent) => {
    if (e.target instanceof HTMLElement && e.target.closest('[data-story-steps]') && (e.key === ' ' || e.key === 'Enter')) return;
    if (e.key === ' ' || e.key === 'k' || e.key === 'K') {
      e.preventDefault();
      if (playing) pause();
      else play();
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      go(index + 1);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      go(index - 1);
    } else if (e.key === 'Home') {
      e.preventDefault();
      replay();
    }
  };

  const progress = (index * SCENE_MS + Math.min(elapsed, SCENE_MS)) / (SCENES.length * SCENE_MS);
  const modal = mode === 'modal';

  return (
    <div
      className={`story story-panel ${modal ? 'flex h-full flex-col sm:p-4' : 'rounded-xl2 p-2 sm:p-3'}`}
      role="region"
      aria-roledescription="film"
      aria-label={`The story of one candidate, ${SCENES.length} scenes, ${STORY_SECONDS} seconds, no sound`}
      onKeyDown={onKey}
    >
      <div
        ref={frame}
        className={`relative overflow-hidden ${
          modal ? 'min-h-0 flex-1 rounded-none sm:rounded-xl2' : 'aspect-[4/5] rounded-xl2 sm:aspect-video'
        }`}
      >
        <AnimatePresence initial={false}>
          <SceneFrame key={scene.id} scene={scene} still={still} playing={playing} />
        </AnimatePresence>
        <p
          className={`story-caption absolute inset-x-3 bottom-3 z-20 mx-auto max-w-3xl rounded-xl px-4 py-3 text-center text-base font-medium text-white sm:bottom-5 sm:text-lg ${
            scene.captionAt === 'right' ? 'sm:left-auto sm:right-5 sm:mx-0 sm:max-w-[46%]' : ''
          }`}
          aria-live={playing ? 'off' : 'polite'}
        >
          <span className="sr-only">
            Scene {index + 1} of {SCENES.length}, {scene.step}:{' '}
          </span>
          {scene.caption}
        </p>
        {ended && (
          <div className="absolute inset-0 z-30 flex items-center justify-center bg-midnight/55">
            <button
              type="button"
              onClick={replay}
              className="story-ctl flex items-center gap-2 rounded-full px-5 py-3 text-base font-semibold"
            >
              <Icon name="play" className="h-5 w-5" /> Watch again
            </button>
          </div>
        )}
      </div>

      <div className={`mt-3 ${modal ? 'px-3 pb-3 sm:px-0 sm:pb-0' : ''}`}>
        <div className="h-1 overflow-hidden rounded-full bg-white/20" aria-hidden="true">
          <div className="h-full rounded-full bg-lime" style={{ width: `${Math.round(progress * 1000) / 10}%` }} />
        </div>
        <ol data-story-steps className="mt-2 flex gap-1 overflow-x-auto pb-1" aria-label="Story steps">
          {SCENES.map((s, i) => (
            <li key={s.id} className="shrink-0">
              <button
                type="button"
                onClick={() => go(i)}
                aria-current={i === index ? 'step' : undefined}
                className={`story-step min-h-9 rounded-full px-3 text-xs font-semibold sm:text-sm ${i === index ? 'is-on' : ''}`}
              >
                <span className="sr-only">Go to step {i + 1}: </span>
                {s.step}
              </button>
            </li>
          ))}
        </ol>
        <div className="mt-2 flex flex-wrap items-center gap-2" role="group" aria-label="Story controls">
          <CtlButton label="Previous scene" icon="chevronLeft" onClick={() => go(index - 1)} disabled={index === 0} />
          {playing ? (
            <CtlButton label="Pause" icon="pause" onClick={pause} wide />
          ) : (
            <CtlButton label={ended ? 'Play again' : 'Play'} icon="play" onClick={play} wide />
          )}
          <CtlButton label="Next scene" icon="chevronRight" onClick={() => go(index + 1)} disabled={last} />
          <CtlButton label="Replay from the start" text="Replay" onClick={replay} />
          <CtlButton label={modal ? 'Skip the story' : 'Skip to the end'} text="Skip" onClick={skip} />
          <span className="ml-auto text-xs tabular-nums story-muted" aria-hidden="true">
            {index + 1} / {SCENES.length}
          </span>
        </div>
        {still && <p className="mt-1 text-xs story-muted">Reduced motion: a slideshow. Use Play or the arrows to move on.</p>}
      </div>
    </div>
  );
}

/** A control. Icon-only buttons are named by `label`; with `text` the name starts with the visible word. */
function CtlButton({
  label,
  icon,
  text,
  onClick,
  disabled,
  wide,
}: {
  label: string;
  icon?: 'play' | 'pause' | 'chevronLeft' | 'chevronRight';
  text?: string;
  onClick: () => void;
  disabled?: boolean;
  wide?: boolean;
}) {
  const visible = wide ? label : text;
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={visible === label ? undefined : label}
      className={`story-ctl inline-flex min-h-10 min-w-10 items-center justify-center gap-1.5 rounded-full text-sm font-semibold disabled:opacity-40 ${
        wide ? 'px-4' : 'px-3'
      }`}
    >
      {icon && <Icon name={icon} className="h-4 w-4" />}
      {visible && <span>{visible}</span>}
    </button>
  );
}

/** The CSS variables for one card spot: `.story-card` in index.css picks the phone or the wide set. */
function spotVars(prefix: 'm' | 'd', spot: CardSpot) {
  return {
    [`--${prefix}-top`]: spot.top === undefined ? 'auto' : `${spot.top}%`,
    [`--${prefix}-bottom`]: spot.bottom === undefined ? 'auto' : `${spot.bottom}%`,
    [`--${prefix}-left`]: spot.side === 'left' ? '4%' : 'auto',
    [`--${prefix}-right`]: spot.side === 'right' ? '4%' : 'auto',
  };
}

/**
 * One scene: a complete picture (the character and HIRA are already in it) with a slow pan and zoom, and the
 * glass card on top. Nothing else is stacked on the picture. A missing picture leaves the teal gradient.
 */
function SceneFrame({ scene, still, playing }: { scene: StoryScene; still: boolean; playing: boolean }) {
  const [broken, setBroken] = useState(false);
  const photo = sceneSources(scene.image);
  const seconds = SCENE_MS / 1000;
  const [s0, x0, y0] = scene.pan.from;
  const [s1, x1, y1] = scene.pan.to;
  const pct = ([x, y]: [number, number]) => `${x}% ${y}%`;
  const vars = {
    '--focus-d': pct(scene.focus.desktop),
    '--focus-m': pct(scene.focus.mobile),
    ...spotVars('d', scene.cardAt.desktop),
    ...spotVars('m', scene.cardAt.mobile),
  } as CSSProperties;
  return (
    <motion.div
      className="absolute inset-0"
      style={{ background: FALLBACK_GRADIENT, ...vars }}
      initial={still ? false : { opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={still ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, transition: { duration: 0.6 } }}
      data-testid={`story-scene-${scene.id}`}
    >
      {!broken && (
        <motion.img
          src={photo.src}
          srcSet={photo.srcSet}
          sizes="(max-width: 639px) 320vw, 100vw"
          width={1344}
          height={756}
          alt={scene.alt}
          decoding="async"
          onError={() => setBroken(true)}
          className="story-img absolute inset-0 h-full w-full object-cover"
          initial={still ? false : { scale: s0, x: `${x0}%`, y: `${y0}%` }}
          animate={still || !playing ? undefined : { scale: s1, x: `${x1}%`, y: `${y1}%` }}
          transition={{ duration: seconds, ease: 'linear' }}
        />
      )}
      <div className="story-shade absolute inset-0" aria-hidden="true" />
      <motion.div
        className="story-card glass-strong absolute z-20 w-[min(12.5rem,50%)] rounded-xl2 p-2.5 sm:w-[17rem] sm:p-4"
        initial={still ? false : { opacity: 0, y: 18 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6, delay: 1.1 }}
      >
        <p className="text-[0.7rem] font-semibold uppercase tracking-wide text-muted sm:text-xs">{scene.card.kicker}</p>
        <p className="mt-0.5 font-display text-base font-semibold leading-tight text-ink sm:text-xl">{scene.card.title}</p>
        {scene.card.meter !== undefined && (
          <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-ink/10" aria-hidden="true">
            <span className="block h-full rounded-full bg-lime" style={{ width: `${Math.round(scene.card.meter * 100)}%` }} />
          </span>
        )}
        {scene.card.detail && <p className="mt-1 text-xs text-ink-soft sm:text-sm">{scene.card.detail}</p>}
      </motion.div>
    </motion.div>
  );
}
