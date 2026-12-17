/**
 * D-184: voice typing with the browser's own speech recognition (Web Speech API). Only the recognised
 * text is used: TalentPath never records, uploads or stores audio. The browser's speech service may
 * send the audio to its provider to recognise it (Chrome and Edge do), which the UI says.
 */
export const VOICE_LANGUAGES = [
  { code: 'en-IN', label: 'English (India)' },
  { code: 'hi-IN', label: 'Hindi' },
  { code: 'te-IN', label: 'Telugu' },
  { code: 'en-US', label: 'English (US)' },
] as const;

export const VOICE_NOTE = "Your browser's speech service may process the audio online. TalentPath never records or stores audio.";
export const VOICE_UNSUPPORTED = 'Voice typing needs a browser with speech recognition, such as Chrome or Edge.';

export interface SpeechResultEvent {
  resultIndex: number;
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>;
}

export interface Recogniser {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function recogniserClass(): (new () => Recogniser) | undefined {
  if (typeof window === 'undefined') return undefined;
  const w = window as unknown as { SpeechRecognition?: new () => Recogniser; webkitSpeechRecognition?: new () => Recogniser };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

export function voiceSupported(): boolean {
  return Boolean(recogniserClass());
}

/** Plain words for the recogniser's error codes. */
export function voiceError(code: string): string {
  if (code === 'not-allowed' || code === 'service-not-allowed')
    return 'Microphone permission was denied. Allow the microphone for this site (the icon in the address bar), then try again.';
  if (code === 'no-speech') return 'No speech was heard. Tap the microphone and speak again.';
  if (code === 'audio-capture') return 'No microphone was found. Check that one is connected.';
  if (code === 'network') return "The browser's speech service could not be reached. Check your connection.";
  return 'Voice typing stopped. Tap the microphone to try again.';
}

/** Splits a value around the cursor and joins recognised speech into it with sensible spaces. */
export function insertAt(before: string, spoken: string, after: string): string {
  const text = spoken.trim();
  if (!text) return before + after;
  const lead = before && !/\s$/.test(before) ? ' ' : '';
  const tail = after && !/^\s/.test(after) ? ' ' : '';
  return `${before}${lead}${text}${tail}${after}`;
}
