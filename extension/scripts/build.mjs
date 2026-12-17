/**
 * D-175, D-178, D-182: build the TalentPath extension.
 *
 *   node scripts/build.mjs [--prod | --site https://your-site.example] [--out dist] [--no-zip] [--publish]
 *
 * 1. Vite builds the popup, the lead page, the help page and the background service worker.
 * 2. manifest.json is written with the site's origin as the only host permission and the public key
 *    from manifest-key.txt ("key"), so the extension ID is the same on every computer.
 * 3. A zip of the folder is written to release/talentpath-extension-<version>.zip (gitignored).
 * 4. --publish also copies it to ../frontend/public/downloads/talentpath-extension.zip with
 *    talentpath-extension.json (version, ID, site, size, SHA-256): the website's download.
 *
 * Site URL: --site, else with --prod SITE_URL (default https://talentpath-akhil.vercel.app),
 * else VITE_SITE_URL, else http://localhost:5173 (local development).
 */
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { build } from 'vite';
import { zipSync } from 'fflate';
import { idFromPublicKey, readPublicKey } from './extension-id.mjs';

export const LIVE_SITE = 'https://talentpath-akhil.vercel.app';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const flag = (name) => {
  const i = args.indexOf(name);
  return i >= 0 ? args[i + 1] : undefined;
};
const prod = args.includes('--prod');
const site = (
  flag('--site') ||
  (prod ? process.env.SITE_URL || LIVE_SITE : process.env.VITE_SITE_URL || 'http://localhost:5173')
).replace(/\/+$/, '');
const outDir = resolve(root, flag('--out') || 'dist');
const zip = !args.includes('--no-zip');
const publish = args.includes('--publish');
const key = readPublicKey();
if (prod && !key) {
  console.error('A production build needs the fixed key: run npm run keygen once (see docs/EXTENSION.md).');
  process.exit(1);
}

let origin;
try {
  const url = new URL(site);
  if (!['https:', 'http:'].includes(url.protocol)) throw new Error('protocol');
  if (url.protocol === 'http:' && !['localhost', '127.0.0.1'].includes(url.hostname)) {
    throw new Error('Use https for anything but localhost.');
  }
  origin = url.origin;
} catch (error) {
  console.error(`The site URL ${JSON.stringify(site)} is not valid: ${error.message}`);
  process.exit(1);
}

process.env.VITE_SITE_URL = origin;
process.env.EXT_OUT_DIR = outDir;
await build({ root, configFile: join(root, 'vite.config.ts'), logLevel: 'warn' });

const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'));
const manifest = {
  manifest_version: 3,
  name: 'TalentPath',
  short_name: 'TalentPath',
  version: pkg.version,
  description: 'TalentPath notifications, quick actions, messages and sourcing leads for recruiters, HR, managers, employees and admins.',
  icons: { 16: 'icons/icon-16.png', 32: 'icons/icon-32.png', 48: 'icons/icon-48.png', 128: 'icons/icon-128.png' },
  action: {
    default_title: 'TalentPath',
    default_popup: 'popup.html',
    default_icon: { 16: 'icons/icon-16.png', 32: 'icons/icon-32.png' },
  },
  background: { service_worker: 'background.js', type: 'module' },
  // D-186: open the popup from any website with the keyboard (change it at chrome://extensions/shortcuts).
  commands: {
    _execute_action: { suggested_key: { default: 'Alt+Shift+K', mac: 'Alt+Shift+K' }, description: 'Open TalentPath' },
  },
  // Minimal on purpose (docs/EXTENSION.md says why each is needed).
  permissions: ['storage', 'alarms', 'notifications', 'contextMenus'],
  host_permissions: [`${origin}/*`],
  // Only asked for (one exact site) if you point Settings at a different TalentPath address.
  optional_host_permissions: ['https://*/*', 'http://localhost/*', 'http://127.0.0.1/*'],
  content_security_policy: { extension_pages: "script-src 'self'; object-src 'self'" },
  minimum_chrome_version: '116',
  // D-182: the public key fixes the extension ID (the private key is never in the package).
  ...(key ? { key } : {}),
};
writeFileSync(join(outDir, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`);

if (zip) {
  const files = {};
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else files[relative(outDir, full).split('\\').join('/')] = readFileSync(full);
    }
  };
  walk(outDir);
  const zipPath = resolve(root, 'release', `talentpath-extension-${pkg.version}.zip`);
  if (!existsSync(dirname(zipPath))) mkdirSync(dirname(zipPath), { recursive: true });
  const bytes = zipSync(files, { level: 9, mtime: new Date('2026-01-01T00:00:00Z') });
  writeFileSync(zipPath, bytes);
  console.log(`Built ${relative(root, outDir)} for ${origin} and ${relative(root, zipPath)}`);
  if (publish) {
    const downloads = resolve(root, '..', 'frontend', 'public', 'downloads');
    mkdirSync(downloads, { recursive: true });
    writeFileSync(join(downloads, 'talentpath-extension.zip'), bytes);
    const info = {
      name: 'TalentPath extension',
      version: pkg.version,
      id: key ? idFromPublicKey(key) : null,
      site: origin,
      file: '/downloads/talentpath-extension.zip',
      bytes: bytes.length,
      sha256: createHash('sha256').update(bytes).digest('hex'),
    };
    writeFileSync(join(downloads, 'talentpath-extension.json'), `${JSON.stringify(info, null, 2)}\n`);
    console.log(`Published ${relative(resolve(root, '..'), join(downloads, 'talentpath-extension.zip'))} (version ${pkg.version})`);
  }
} else {
  console.log(`Built ${relative(root, outDir)} for ${origin}`);
}
if (key) console.log(`Extension ID: ${idFromPublicKey(key)} (set EXTENSION_ID on Render to this)`);
