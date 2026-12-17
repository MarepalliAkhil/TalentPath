/**
 * D-184: voice typing in the extension (the browser's own speech recognition; only text is kept,
 * never audio). A popup cannot show the microphone permission prompt reliably, so the first time a
 * small extension page (mic.html) asks for it; after that the popup can listen.
 */
export const VOICE_LANGUAGES = [
  { code: 'en-IN', label: 'English (India)' },
  { code: 'hi-IN', label: 'Hindi' },
  { code: 'te-IN', label: 'Telugu' },
  { code: 'en-US', label: 'English (US)' },
];
export const VOICE_NOTE = "Your browser's speech service may process the audio online. TalentPath never records or stores audio.";

export interface Recogniser {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function recogniserClass(): (new () => Recogniser) | undefined {
  const w = globalThis as unknown as { SpeechRecognition?: new () => Recogniser; webkitSpeechRecognition?: new () => Recogniser };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

export function insertAt(before: string, spoken: string, after: string): string {
  const text = spoken.trim();
  if (!text) return before + after;
  const lead = before && !/\s$/.test(before) ? ' ' : '';
  const tail = after && !/^\s/.test(after) ? ' ' : '';
  return `${before}${lead}${text}${tail}${after}`;
}

/** 'granted', 'denied' or 'prompt' for the extension's own pages. */
export async function micPermission(): Promise<string> {
  try {
    const status = await navigator.permissions.query({ name: 'microphone' as PermissionName });
    return status.state;
  } catch {
    return 'prompt';
  }
}

export const DENIED_HELP =
  'The microphone is blocked for the TalentPath extension. Open the extension\'s microphone page again, click the ' +
  'microphone icon in the address bar and choose Allow (Chrome: Settings, Privacy and security, Site settings, ' +
  'Microphone; Edge: Settings, Cookies and site permissions, Microphone). Windows: Settings, Privacy and security, ' +
  'Microphone must allow desktop apps.';
