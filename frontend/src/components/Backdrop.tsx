import { useEffect, useRef, useState } from 'react';
import { useStill } from '@/lib/appearance';
import { backgroundSources, PORTRAIT_QUERY, type BackgroundName } from '@/lib/images';

/** One photo layer: a <picture> with the portrait copy for phones; hides itself if the file is missing. */
function Photo({ name, eager, opacity = 1 }: { name: BackgroundName; eager: boolean; opacity?: number }) {
  const [missing, setMissing] = useState(false);
  const { wide, tall } = backgroundSources(name);
  const img = useRef<HTMLImageElement>(null);

  useEffect(() => setMissing(false), [name]);

  // Development check: a photo shown larger than its file is blurry (docs/DESIGN.md, "no upscaling").
  const onLoad = () => {
    if (!import.meta.env.DEV || !img.current) return;
    const el = img.current;
    const needed = Math.max(el.clientWidth, (el.clientHeight * el.naturalWidth) / Math.max(1, el.naturalHeight)) * window.devicePixelRatio;
    if (el.naturalWidth && needed > el.naturalWidth * 1.25) {
      console.info(`[design] ${name}: shown at ${Math.round(needed)} px from a ${el.naturalWidth} px file (upscaled).`);
    }
  };

  if (missing) return null;
  return (
    <picture>
      {tall && <source media={PORTRAIT_QUERY} srcSet={tall.srcSet ?? tall.src} sizes="100vw" />}
      <img
        ref={img}
        src={wide.src}
        srcSet={wide.srcSet}
        sizes="100vw"
        alt=""
        decoding="async"
        loading={eager ? 'eager' : 'lazy'}
        // React 18 does not know fetchPriority yet; the lower-case attribute reaches the DOM.
        {...{ fetchpriority: eager ? 'high' : 'low' }}
        style={{ opacity }}
        onLoad={onLoad}
        onError={() => setMissing(true)}
        data-testid={`backdrop-${name}`}
      />
    </picture>
  );
}

/**
 * The page's background photo, fixed behind everything, under a soft dark scrim (src/index.css,
 * `.backdrop`). With `crossfade`, later photos fade in slowly as the page scrolls (the home page);
 * they load only once the visitor starts scrolling, and never with "Reduce motion".
 */
export function Backdrop({ name, crossfade = [] }: { name: BackgroundName; crossfade?: BackgroundName[] }) {
  const still = useStill();
  const layers = still ? [] : crossfade.filter((n) => n !== name);
  const [progress, setProgress] = useState(0);
  const [started, setStarted] = useState(false);

  useEffect(() => {
    if (!layers.length) return;
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        setProgress(Math.min(1, window.scrollY / max));
        if (window.scrollY > 40) setStarted(true);
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('scroll', onScroll);
    };
  }, [layers.length]);

  // Layer i (1-based) fades in over its own slice of the scroll.
  const opacityOf = (i: number) => {
    const slice = 1 / (layers.length + 1);
    return Math.min(1, Math.max(0, (progress - slice * i + slice * 0.6) / (slice * 0.8)));
  };

  return (
    <div className="backdrop" aria-hidden="true" data-backdrop={name}>
      <Photo name={name} eager />
      {started && layers.map((layer, i) => <Photo key={layer} name={layer} eager={false} opacity={opacityOf(i + 1)} />)}
    </div>
  );
}
