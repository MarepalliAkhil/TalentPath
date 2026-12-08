import routes from './background-routes.json';
import manifest from '@/generated/images.json';

/**
 * Background photos and HIRA's poses (docs/DESIGN.md). `src/generated/images.json` is written by
 * `npm run images` and lists the sized copies of each file; when an entry is missing the original file
 * is used, and when the file itself is missing the page shows its gradient (backgrounds) or the
 * initials avatar (HIRA), never a broken image.
 */
export type BackgroundName = 'bg-home' | 'bg-auth' | 'bg-dashboard' | 'bg-onboarding' | 'bg-recruiters';

interface Entry {
  src: string;
  width: number;
  height: number;
  variants: { w: number; src: string }[];
}
const images = manifest as unknown as {
  backgrounds: Record<string, Entry>;
  hira: Record<string, Entry>;
  hero?: Record<string, Entry & { alpha?: boolean }>;
  departments?: Record<string, Entry>;
};

/** The background for a path (first matching rule in background-routes.json). */
export function backgroundFor(pathname: string, fallback?: BackgroundName): BackgroundName {
  for (const [pattern, name] of routes.routes) {
    const hit = pattern.endsWith('*') ? pathname.startsWith(pattern.slice(0, -1)) : pathname === pattern;
    if (hit) return name as BackgroundName;
  }
  return fallback ?? (routes.default as BackgroundName);
}

export interface Sources {
  src: string;
  srcSet?: string;
  width: number;
}

function sources(entry: Entry | undefined, original: string): Sources {
  if (!entry || !entry.variants.length) return { src: original, width: 0 };
  const sorted = [...entry.variants].sort((a, b) => a.w - b.w);
  return {
    src: sorted[sorted.length - 1].src,
    srcSet: sorted.map((v) => `${v.src} ${v.w}w`).join(', '),
    width: sorted[sorted.length - 1].w,
  };
}

/** Landscape and portrait (phone) sources for a background. */
export function backgroundSources(name: BackgroundName) {
  return {
    wide: sources(images.backgrounds[name], `/backgrounds/${name}.webp`),
    tall: images.backgrounds[`${name}-mobile`] ? sources(images.backgrounds[`${name}-mobile`], `/backgrounds/${name}-mobile.webp`) : null,
  };
}

/** Portrait phones use the -mobile photo (a media query, never user-agent sniffing). */
export { PORTRAIT_QUERY } from '../../build/bootData';

export const HIRA_POSES = [
  'idle',
  'welcome',
  'explain',
  'point-right',
  'report',
  'thumbs-up',
  'thinking',
  'attention',
  'concerned',
  'celebrate',
  'calendar',
  'documents',
  'handover',
  'avatar',
] as const;
export type HiraPose = (typeof HIRA_POSES)[number];

/** A pose's sized copies, then the plain hira.webp; the component falls back to initials after that. */
export function hiraSources(pose?: HiraPose): Sources[] {
  const list: Sources[] = [];
  if (pose) list.push(sources(images.hira[`hira-${pose}`], `/hira/hira-${pose}.webp`));
  list.push(sources(images.hira.hira, '/hira/hira.webp'));
  return list;
}

/**
 * Home hero layers (public/hero/). The mountain and the climber poses need a transparent background,
 * which `npm run images` cuts out (`alpha: true` in the manifest); without those copies the hero uses
 * hero-full.webp instead, and without that the teal gradient. Never a broken image.
 */
export type HeroLayer =
  'hero-sky' | 'hero-sky-mobile' | 'hero-full' | 'hero-mountain' | 'climber-walk' | 'climber-reach' | 'climber-summit';

export function heroSources(name: HeroLayer): Sources {
  return sources(images.hero?.[name], `/hero/${name}.webp`);
}

/** True when the cut-out mountain and all three climber poses exist (otherwise: hero-full.webp). */
export function heroLayered(): boolean {
  return (['hero-mountain', 'climber-walk', 'climber-reach', 'climber-summit'] as const).every((n) => images.hero?.[n]?.alpha);
}

/** Which of the six department photos suits a department (by words in its slug). */
const DEPARTMENT_PHOTO: [RegExp, string][] = [
  [/data|analytic|finance/, 'data'],
  [/design|product|ux/, 'design'],
  [/people|hr|talent/, 'hr'],
  [/sales|market|growth/, 'sales'],
  [/support|success|service/, 'support'],
];

/** A department photo's sized copies (public/departments/), or the original file. */
export function departmentSources(slug: string): Sources {
  const name = DEPARTMENT_PHOTO.find(([re]) => re.test(slug))?.[1] ?? 'engineering';
  return sources(images.departments?.[`dept-${name}`], `/departments/dept-${name}.webp`);
}
