/**
 * npm run images: sized WebP copies of the page backgrounds and HIRA's poses (docs/DESIGN.md).
 *
 * - Backgrounds (public/backgrounds/*.webp): 640, 1080, 1600 and 2400 px wide, but never wider than the
 *   original (upscaling only adds blur); the original width is always included as the largest size.
 * - HIRA (public/hira/*.webp): 64, 128, 256 and 512 px squares, never larger than the original. The poses
 *   were exported on a white background, so the copies get a transparent one: the white that touches the
 *   image edge is removed (the black outline stops it, so white gloves and eyes stay), with a soft edge.
 * - Home hero (public/hero/, Prompt 13): the sky and hero-full like the backgrounds; the mountain and the
 *   three climber poses (exported on white) get a transparent background the same way as HIRA, at 256 to
 *   1024 px, and are marked `alpha: true` (without them the hero falls back to hero-full.webp).
 * - Department photos (public/departments/): 640, 1080 and 1600 px wide.
 * - Story film (public/story/): the eight complete scenes (scene-N-name.webp, 16:9, the character and HIRA are
 *   already in the picture) at 640, 1080 and 1600 px wide, never above the original (1344 px today). Other files
 *   in that folder (the old person-* cut-outs, climber-walk) are left alone and no longer sized.
 * - Writes public/<folder>/generated/<name>-<width>.webp and src/generated/images.json, which the app
 *   reads to build srcset lists. Originals are never changed or deleted.
 *
 * Run it again whenever you replace an image. Needs the `sharp` dev dependency.
 */
import { existsSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const root = fileURLToPath(new URL('..', import.meta.url));
const BACKGROUND_WIDTHS = [640, 1080, 1600, 2400];
const HIRA_SIZES = [64, 128, 256, 512];
const CUTOUT_SIZES = [256, 512, 768, 1024];
const DEPARTMENT_WIDTHS = [640, 1080, 1600];
const HERO_CUTOUTS = new Set(['hero-mountain', 'climber-walk', 'climber-reach', 'climber-summit']);
const STORY_SCENE = /^scene-\d+-.+\.webp$/;
const QUALITY = 78;

/**
 * RGB pixels in, RGBA out: white that touches the image edge becomes transparent, with a 2 px soft edge.
 * With `holes` (the hero), large pure-white pockets enclosed by the figure (between the climber's legs,
 * among the island's roots) go too; HIRA keeps hers, because her gloves and eyes are white.
 */
function clearWhite(data, w, h, holes = false) {
  const n = w * h;
  const low = new Uint8Array(n);
  for (let i = 0; i < n; i += 1) low[i] = Math.min(data[3 * i], data[3 * i + 1], data[3 * i + 2]);
  const region = new Uint8Array(n);
  const queue = new Int32Array(n);
  let head = 0;
  let tail = 0;
  const push = (i) => {
    if (!region[i] && low[i] > 225) {
      region[i] = 1;
      queue[tail++] = i;
    }
  };
  for (let x = 0; x < w; x += 1) {
    push(x);
    push((h - 1) * w + x);
  }
  for (let y = 0; y < h; y += 1) {
    push(y * w);
    push(y * w + w - 1);
  }
  while (head < tail) {
    const i = queue[head++];
    const x = i % w;
    if (x > 0) push(i - 1);
    if (x < w - 1) push(i + 1);
    if (i >= w) push(i - w);
    if (i < n - w) push(i + w);
  }
  if (holes) {
    // Enclosed pockets: very white areas larger than 0.04 % of the image.
    const minArea = Math.max(64, Math.round(n * 0.0004));
    const seen = new Uint8Array(n);
    const pocket = new Int32Array(n);
    for (let start = 0; start < n; start += 1) {
      if (region[start] || seen[start] || low[start] <= 235) continue;
      let size = 0;
      let qh = 0;
      seen[start] = 1;
      pocket[size++] = start;
      while (qh < size) {
        const i = pocket[qh++];
        const x = i % w;
        const next = [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i >= w ? i - w : -1, i < n - w ? i + w : -1];
        for (const j of next) {
          if (j >= 0 && !seen[j] && !region[j] && low[j] > 235) {
            seen[j] = 1;
            pocket[size++] = j;
          }
        }
      }
      if (size >= minArea) for (let k = 0; k < size; k += 1) region[pocket[k]] = 1;
    }
  }
  const near = (i) => {
    const x = i % w;
    const y = (i - x) / w;
    for (let dy = -2; dy <= 2; dy += 1)
      for (let dx = -2; dx <= 2; dx += 1) {
        const yy = y + dy;
        const xx = x + dx;
        if (yy >= 0 && yy < h && xx >= 0 && xx < w && region[yy * w + xx]) return true;
      }
    return false;
  };
  const out = Buffer.alloc(n * 4);
  for (let i = 0; i < n; i += 1) {
    let a = region[i] ? 0 : 1;
    if (!region[i] && low[i] > 180 && near(i)) a = Math.min(1, Math.max(0, (255 - low[i]) / 75));
    for (let c = 0; c < 3; c += 1) {
      const v = data[3 * i + c];
      out[4 * i + c] = a > 0 ? Math.min(255, Math.max(0, Math.round((v - (1 - a) * 255) / a))) : 0;
    }
    out[4 * i + 3] = Math.round(a * 255);
  }
  return out;
}

async function cutout(file, holes = false) {
  const { data, info } = await sharp(file).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  return { raw: clearWhite(data, info.width, info.height, holes), info: { width: info.width, height: info.height, channels: 4 } };
}

/**
 * `square`: every file is a square with a white background to cut out (HIRA). `cutouts`: only these
 * names are (the hero), with `cutoutWidths`; the rest of the folder is sized like a photo.
 */
async function sized(folder, widths, square, { cutouts = null, cutoutWidths = widths, only = null } = {}) {
  const dir = join(root, 'public', folder);
  if (!existsSync(dir)) return {};
  const out = join(dir, 'generated');
  mkdirSync(out, { recursive: true });
  const result = {};
  const files = readdirSync(dir)
    .filter((f) => f.endsWith('.webp') && (!only || only.test(f)))
    .sort();
  for (const file of files) {
    const name = basename(file, '.webp');
    const meta = await sharp(join(dir, file)).metadata();
    const isCut = square || Boolean(cutouts?.has(name));
    const sizes = cutouts?.has(name) ? cutoutWidths : widths;
    const largest = isCut ? Math.min(meta.width, meta.height) : meta.width;
    const keep = [...new Set([...sizes.filter((w) => w < largest), Math.min(largest, Math.max(...sizes))])];
    const variants = [];
    const clear = isCut ? await cutout(join(dir, file), Boolean(cutouts?.has(name))) : null;
    for (const w of keep) {
      const target = join(out, `${name}-${w}.webp`);
      if (clear) {
        await sharp(clear.raw, { raw: clear.info })
          .resize({ width: w, height: w, fit: 'cover' })
          .webp({ quality: 82, alphaQuality: 90, effort: 5 })
          .toFile(target);
      } else {
        await sharp(join(dir, file)).resize({ width: w }).webp({ quality: QUALITY, effort: 5 }).toFile(target);
      }
      variants.push({ w, src: `/${folder}/generated/${name}-${w}.webp` });
    }
    const skipped = sizes.filter((w) => w > largest);
    result[name] = { src: `/${folder}/${file}`, width: meta.width, height: meta.height, variants, skipped };
    if (cutouts?.has(name)) result[name].alpha = true;
    const note = skipped.length ? `  (skipped ${skipped.join(', ')}: the original is only ${largest} px)` : '';
    console.log(`${folder}/${file}: ${keep.join(', ')} px${note}`);
  }
  return result;
}

async function main() {
  const manifest = {
    note: 'Generated by `npm run images` (scripts/optimise-images.mjs). Do not edit by hand.',
    backgrounds: await sized('backgrounds', BACKGROUND_WIDTHS, false),
    hira: await sized('hira', HIRA_SIZES, true),
    hero: await sized('hero', BACKGROUND_WIDTHS, false, { cutouts: HERO_CUTOUTS, cutoutWidths: CUTOUT_SIZES }),
    departments: await sized('departments', DEPARTMENT_WIDTHS, false),
    story: await sized('story', DEPARTMENT_WIDTHS, false, { only: STORY_SCENE }),
  };
  mkdirSync(join(root, 'src', 'generated'), { recursive: true });
  writeFileSync(join(root, 'src', 'generated', 'images.json'), `${JSON.stringify(manifest, null, 2)}\n`);
  console.log('Wrote src/generated/images.json');
}

await main();
