/**
 * D-182: the extension's ID from its public key (what Chrome and Edge do): SHA-256 of the key's DER
 * bytes, first 32 hex digits, each digit 0-f written as a letter a-p.
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
/** The PUBLIC key (base64 DER), safe to commit; it fixes the ID on every computer. */
export const PUBLIC_KEY_FILE = join(ROOT, 'manifest-key.txt');
/** The PRIVATE key: gitignored, kept only on your computer, needed only for store publishing. */
export const PRIVATE_KEY_FILE = join(ROOT, 'keys', 'talentpath-extension.pem');

export function idFromPublicKey(base64Der) {
  const hex = createHash('sha256').update(Buffer.from(base64Der, 'base64')).digest('hex').slice(0, 32);
  return [...hex].map((c) => String.fromCharCode(97 + parseInt(c, 16))).join('');
}

export function readPublicKey() {
  if (!existsSync(PUBLIC_KEY_FILE)) return null;
  const key = readFileSync(PUBLIC_KEY_FILE, 'utf8').replace(/\s+/g, '');
  return key || null;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const key = readPublicKey();
  if (!key) {
    console.error('No manifest-key.txt yet. Run: npm run keygen');
    process.exit(1);
  }
  console.log(idFromPublicKey(key));
}
