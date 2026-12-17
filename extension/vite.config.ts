import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

/**
 * D-175: the extension is plain TypeScript bundled by Vite. Everything ships inside the package (no
 * remote code): the popup, the lead page and the background service worker are separate entries.
 * scripts/build.mjs runs this build, then writes manifest.json and the zip.
 */
const here = (path: string) => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
  base: './',
  build: {
    outDir: process.env.EXT_OUT_DIR || 'dist',
    emptyOutDir: true,
    target: 'chrome116',
    modulePreload: false,
    sourcemap: false,
    rollupOptions: {
      input: {
        popup: here('./popup.html'),
        lead: here('./lead.html'),
        help: here('./help.html'),
        mic: here('./mic.html'),
        background: here('./src/background.ts'),
      },
      output: {
        entryFileNames: (chunk) => (chunk.name === 'background' ? 'background.js' : 'assets/[name]-[hash].js'),
        chunkFileNames: 'assets/[name]-[hash].js',
        assetFileNames: 'assets/[name]-[hash][extname]',
      },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.ts'],
  },
});
