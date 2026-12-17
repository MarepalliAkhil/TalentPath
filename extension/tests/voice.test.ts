import { afterEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_PREFS } from '../src/lib/prefs';
import { DEFAULT_SETTINGS } from '../src/lib/storage';
import { diagnosticsText, renderSettings, voiceTools } from '../src/popup/views';

/** D-182 and D-184: the Settings diagnostics and test button, voice typing in the popup, the microphone page. */
afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.resetModules();
});
const flush = () => new Promise((r) => setTimeout(r, 0));
const mount = (el: HTMLElement) => (document.body.append(el), el);
const button = (root: Element, text: string) =>
  Array.from(root.querySelectorAll('button')).find((b) => b.textContent?.trim() === text) as HTMLButtonElement;

class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = '';
  interimResults = false;
  continuous = false;
  onresult: ((e: unknown) => void) | null = null;
  onerror: ((e: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  constructor() {
    FakeRecognition.last = this;
  }
  start() {}
  stop() {
    this.onend?.();
  }
}

describe('settings diagnostics and the test notification', () => {
  it('shows the last check, its result, the permission and quiet hours, and sends a test', async () => {
    const onTest = vi.fn(async () => undefined);
    const onHelp = vi.fn();
    const root = mount(
      renderSettings(
        DEFAULT_SETTINGS,
        DEFAULT_PREFS,
        null,
        { onSave: vi.fn(), onSignOut: vi.fn(), onTest, onHelp },
        { lastCheck: new Date(Date.now() - 2 * 60_000).toISOString(), lastResult: 'OK: 1 new, 1 shown', permission: 'denied', quietNow: false },
      ),
    );
    const line = root.querySelector('#diagnostics')!.textContent!;
    expect(line).toContain('Last check: 2 min ago');
    expect(line).toContain('result: OK: 1 new, 1 shown');
    expect(line).toContain('browser notifications: blocked');
    expect(line).toContain('quiet hours now: no');
    expect(root.textContent).toContain('This browser blocks notifications from TalentPath');
    button(root, 'Send a test notification').click();
    await flush();
    expect(onTest).toHaveBeenCalledTimes(1);
    expect(root.textContent).toContain('It should pop up within a few seconds');
    button(root, 'Not seeing notifications? Help for Windows').click();
    expect(onHelp).toHaveBeenCalled();
  });

  it('reads well before the first check', () => {
    expect(diagnosticsText({ lastCheck: null, lastResult: '', permission: 'granted', quietNow: true })).toBe(
      'Last check: not yet · result: none yet · browser notifications: allowed · quiet hours now: yes',
    );
  });
});

describe('voice typing in the popup', () => {
  it('is not offered where the browser has no speech recognition', () => {
    const area = document.createElement('textarea');
    const root = mount(voiceTools(area, vi.fn()));
    expect(root.querySelector('button')).toBeNull();
    expect(root.getAttribute('title')).toContain('not available');
  });

  it('opens the permission page first, then listens and inserts text at the cursor', async () => {
    vi.stubGlobal('webkitSpeechRecognition', FakeRecognition);
    const area = document.createElement('textarea');
    area.value = 'Hi there';
    document.body.append(area);
    let allowed = false;
    const ensureMic = vi.fn(async () => allowed);
    const root = mount(voiceTools(area, ensureMic));
    button(root, 'Voice typing').click();
    await flush();
    expect(root.textContent).toContain('Allow the microphone in the page that opened');
    expect(FakeRecognition.last).toBeNull();
    allowed = true;
    area.setSelectionRange(2, 2);
    button(root, 'Voice typing').click();
    await flush();
    expect(root.querySelector('[role="status"]')!.textContent).toContain('Listening...');
    expect(root.textContent).toContain('may process the audio online');
    const r = FakeRecognition.last!;
    r.onresult!({ resultIndex: 0, results: [Object.assign([{ transcript: 'Asha' }], { isFinal: true })] });
    expect(area.value).toBe('Hi Asha there');
    button(root, 'Stop').click();
    expect(button(root, 'Voice typing').getAttribute('aria-pressed')).toBe('false');
    expect(area.value).toBe('Hi Asha there');
  });
});

describe('microphone permission page', () => {
  function page() {
    document.body.innerHTML = '<main id="app"></main>';
    const store: Record<string, unknown> = {};
    vi.stubGlobal('chrome', { storage: { local: { set: vi.fn(async (v: Record<string, unknown>) => Object.assign(store, v)) } } });
    return store;
  }

  it('asks once, records nothing and remembers it', async () => {
    const store = page();
    const stop = vi.fn();
    vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop }] })) } });
    await import('../src/mic/main');
    button(document.body, 'Allow the microphone').click();
    await flush();
    await flush();
    expect(stop).toHaveBeenCalled(); // the stream is stopped at once
    expect(store.micAllowed).toBe(true);
    expect(document.body.textContent).toContain('Go back to the TalentPath popup');
  });

  it('explains what to do when the microphone is denied', async () => {
    page();
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: { getUserMedia: vi.fn(async () => Promise.reject(new DOMException('no', 'NotAllowedError'))) },
    });
    await import('../src/mic/main');
    button(document.body, 'Allow the microphone').click();
    await flush();
    await flush();
    expect(document.body.textContent).toContain('The microphone is blocked for the TalentPath extension');
  });
});
