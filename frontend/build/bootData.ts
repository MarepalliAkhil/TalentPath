/**
 * The JSON block public/boot.js reads before the first paint (Prompt 6): the background route map and
 * each background's srcset, built exactly like src/lib/images.ts builds the page's <img>, so the file
 * boot.js preloads is the file the page shows.
 */
export interface BootRoutes {
  default: string;
  routes: string[][];
}
export interface BootManifest {
  backgrounds?: Record<string, { src: string; variants: { w: number; src: string }[] }>;
}

export const PORTRAIT_QUERY = '(orientation: portrait) and (max-width: 900px)';

export function bootData(routes: BootRoutes, manifest: BootManifest) {
  const images: Record<string, { src: string; srcset?: string }> = {};
  for (const [name, entry] of Object.entries(manifest.backgrounds ?? {})) {
    const sorted = [...entry.variants].sort((a, b) => a.w - b.w);
    images[name] = sorted.length
      ? { src: sorted[sorted.length - 1].src, srcset: sorted.map((v) => `${v.src} ${v.w}w`).join(', ') }
      : { src: entry.src };
  }
  return { default: routes.default, routes: routes.routes, portrait: PORTRAIT_QUERY, images };
}

/** The <script> tags for index.html: the data block (not executed) and boot.js. */
export function bootTags(data: ReturnType<typeof bootData>) {
  const json = JSON.stringify(data).replaceAll('<', '\\u003c');
  return `<script id="tp-boot" type="application/json">${json}</script>\n    <script src="/boot.js"></script>`;
}
