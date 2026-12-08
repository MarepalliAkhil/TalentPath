import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { useStill } from '@/lib/appearance';
import { backgroundFor, backgroundSources, PORTRAIT_QUERY, type BackgroundName } from '@/lib/images';

/** One photo layer: a <picture> with the portrait copy for phones; hides itself if the file is missing. */
function Photo({ name, eager, shown, onReady }: { name: BackgroundName; eager: boolean; shown: boolean; onReady?: () => void }) {
  const [missing, setMissing] = useState(false);
  const { wide, tall } = backgroundSources(name);
  const img = useRef<HTMLImageElement>(null);

  useEffect(() => setMissing(false), [name]);
  // A cached file can finish before React attaches onLoad.
  useEffect(() => {
    if (img.current?.complete && img.current.naturalWidth) onReady?.();
  }, [onReady]);

  // Development check: a photo shown larger than its file is blurry (docs/DESIGN.md, "no upscaling").
  const onLoad = () => {
    onReady?.();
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
        style={{ opacity: shown ? 1 : 0 }}
        onLoad={onLoad}
        onError={() => {
          setMissing(true);
          onReady?.();
        }}
        data-testid={`backdrop-${name}`}
      />
    </picture>
  );
}

interface Layer {
  name: BackgroundName;
  key: number;
  shown: boolean;
}

/**
 * The page's background photo, fixed behind everything, under a soft scrim (src/index.css, `.backdrop`).
 * When the photo changes, the new one fades in over the old (600 ms) once it has loaded, then the old one
 * is dropped; when it stays the same nothing reloads. A missing file leaves the teal gradient.
 */
export function Backdrop({ name }: { name: BackgroundName }) {
  const still = useStill();
  const [layers, setLayers] = useState<Layer[]>([{ name, key: 0, shown: true }]);

  useEffect(() => {
    setLayers((prev) => {
      const top = prev[prev.length - 1];
      if (top.name === name) return prev;
      return [...prev.filter((l) => l.shown).slice(-1), { name, key: top.key + 1, shown: false }];
    });
  }, [name]);

  const reveal = (key: number) =>
    setLayers((prev) =>
      prev.some((l) => l.key === key && !l.shown) ? prev.map((l) => (l.key === key ? { ...l, shown: true } : l)) : prev,
    );

  // Once the newest layer is showing, the ones under it go after the crossfade.
  const top = layers[layers.length - 1];
  useEffect(() => {
    if (!top.shown || layers.length === 1) return;
    const timer = window.setTimeout(() => setLayers((prev) => prev.slice(-1)), still ? 0 : 650);
    return () => window.clearTimeout(timer);
  }, [top.shown, top.key, layers.length, still]);

  return (
    <div className="backdrop" aria-hidden="true" data-backdrop={name}>
      {layers.map((layer, i) => (
        <Photo
          key={layer.key}
          name={layer.name}
          eager={i === layers.length - 1}
          shown={layer.shown}
          onReady={layer.shown ? undefined : () => reveal(layer.key)}
        />
      ))}
    </div>
  );
}

/** Where people usually go next from each photo: fetched quietly once the page is idle. */
const NEXT: Partial<Record<BackgroundName, BackgroundName>> = {
  'bg-home': 'bg-auth',
  'bg-recruiters': 'bg-auth',
  'bg-auth': 'bg-dashboard',
  'bg-onboarding': 'bg-dashboard',
};

function prefetch(name: BackgroundName) {
  const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  if (connection?.saveData) return;
  const { wide, tall } = backgroundSources(name);
  const portrait = tall && window.matchMedia?.(PORTRAIT_QUERY).matches;
  const pick = portrait && tall ? tall : wide;
  const img = new Image();
  img.decoding = 'async';
  if (pick.srcSet) {
    img.sizes = '100vw';
    img.srcset = pick.srcSet;
  }
  img.src = pick.src;
}

const SetBackground = createContext<(name: BackgroundName) => void>(() => undefined);

/**
 * One persistent background for the whole app, outside the routed pages, so moving between pages
 * (and between the public site and the signed-in app) crossfades instead of reloading. Layouts say
 * which photo they want with useBackground().
 */
export function BackgroundProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const [name, setName] = useState<BackgroundName>(() => backgroundFor(pathname));

  useEffect(() => {
    const next = NEXT[name];
    if (!next || typeof Image === 'undefined' || import.meta.env.MODE === 'test') return;
    const timer = window.setTimeout(() => prefetch(next), 2500);
    return () => window.clearTimeout(timer);
  }, [name]);

  return (
    <SetBackground.Provider value={setName}>
      <Backdrop name={name} />
      {children}
    </SetBackground.Provider>
  );
}

/** A layout picks the photo for its page; set before paint, so the first frame is already right. */
// eslint-disable-next-line react-refresh/only-export-components -- the hook belongs with its provider
export function useBackground(name: BackgroundName) {
  const set = useContext(SetBackground);
  useLayoutEffect(() => set(name), [name, set]);
}
