/**
 * D-182: make the extension's fixed key pair, once.
 *
 *   npm run keygen
 *
 * - manifest-key.txt: the PUBLIC key (base64 DER). The build puts it in manifest.json "key", so the
 *   extension has the same ID on every computer (and EXTENSION_ID on Render never changes). Commit it.
 * - keys/talentpath-extension.pem: the PRIVATE key. Gitignored; keep a copy somewhere safe. It is
 *   only needed if you publish to the Chrome Web Store and want the store to keep this same ID.
 *
 * It never replaces existing keys: a new pair would change the ID.
 */
import { generateKeyPairSync } from 'node:crypto';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { idFromPublicKey, PRIVATE_KEY_FILE, PUBLIC_KEY_FILE, readPublicKey } from './extension-id.mjs';

const existing = readPublicKey();
if (existing) {
  console.log(`Keys already exist; keeping them. Extension ID: ${idFromPublicKey(existing)}`);
  process.exit(0);
}
const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const der = publicKey.export({ type: 'spki', format: 'der' }).toString('base64');
mkdirSync(dirname(PRIVATE_KEY_FILE), { recursive: true });
if (existsSync(PRIVATE_KEY_FILE)) {
  console.error(`${PRIVATE_KEY_FILE} exists but manifest-key.txt does not. Not touching either; fix by hand.`);
  process.exit(1);
}
writeFileSync(PRIVATE_KEY_FILE, privateKey.export({ type: 'pkcs8', format: 'pem' }), { mode: 0o600 });
writeFileSync(PUBLIC_KEY_FILE, `${der}\n`);
console.log(`Extension ID: ${idFromPublicKey(der)}`);
console.log('Public key: extension/manifest-key.txt (commit it). Private key: extension/keys/ (gitignored, back it up).');
