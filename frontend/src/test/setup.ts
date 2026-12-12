import '@testing-library/jest-dom/vitest';
import { afterEach, beforeAll, vi } from 'vitest';
import { cleanup, configure } from '@testing-library/react';

// Whole-app renders load many modules on first use; on a busy or slow machine "find…" queries need more than
// the default 1 s (the run that timed out took 114 s instead of the usual 38 s).
configure({ asyncUtilTimeout: 5000 });

// matchMedia that honours "(min-width: Npx)" against window.innerWidth. The test browser also
// "prefers reduced motion", so the glass UI (Prompt 6) renders every animated element in its final state.
function matchMedia(query: string): MediaQueryList {
  const min = /min-width:\s*(\d+)px/.exec(query);
  const matches = min ? window.innerWidth >= Number(min[1]) : /prefers-reduced-motion:\s*reduce/.test(query);
  return {
    matches,
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  } as MediaQueryList;
}

Object.defineProperty(window, 'matchMedia', { writable: true, value: matchMedia });
window.scrollTo = () => undefined;
// jsdom has no canvas; axe only uses it to detect icon fonts.
// No real sockets in unit tests.
class FakeSocket {
  onmessage: ((e: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;
  close() {}
}
Object.defineProperty(window, 'WebSocket', { writable: true, value: FakeSocket });
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as HTMLCanvasElement['getContext'];
// Recharts' ResponsiveContainer needs ResizeObserver, which jsdom lacks.
class FakeResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.defineProperty(window, 'ResizeObserver', { writable: true, value: FakeResizeObserver });
// Speech synthesis for HIRA's spoken briefing.
class FakeUtterance {
  text: string;
  lang = '';
  voice: unknown = null;
  onend: (() => void) | null = null;
  constructor(text: string) {
    this.text = text;
  }
}
Object.defineProperty(window, 'SpeechSynthesisUtterance', { writable: true, value: FakeUtterance });
Object.defineProperty(window, 'speechSynthesis', {
  writable: true,
  value: {
    speak: vi.fn(),
    cancel: vi.fn(),
    pause: vi.fn(),
    resume: vi.fn(),
    getVoices: vi.fn(() => []),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  },
});
document.documentElement.lang = 'en';

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
  vi.unstubAllGlobals();
  document.head.querySelectorAll('#jobposting-ld, link[rel="canonical"], meta[name="robots"]').forEach((el) => el.remove());
});

// Pages load on demand in the app (D-170); tests render them synchronously, so fetch every page first.
beforeAll(async () => {
  const { preloadAllPages } = await import('@/lib/lazyPage');
  await import('@/App');
  await preloadAllPages();
}, 60_000);
