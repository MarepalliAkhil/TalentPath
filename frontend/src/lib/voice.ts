/**
 * HIRA's voice (Prompt 3): the browser's own speech synthesis, a female voice when the device has one.
 *
 * Order: the voice this person chose before (saved per user on this device, because voices differ
 * between devices) → a female en-IN voice → a female English voice → any en-IN voice → any English voice
 * → the browser default. "Female" is read from the voice name, since browsers expose no gender field.
 */

export interface VoiceLike {
  name: string;
  lang: string;
  default?: boolean;
  localService?: boolean;
  voiceURI?: string;
}

/** Names that indicate a female voice on common systems (Windows, macOS, iOS, Android, Chrome). */
export const FEMALE_HINTS = [
  'female',
  'woman',
  'heera',
  'veena',
  'zira',
  'samantha',
  'raveena',
  'kalpana',
  'swara',
  'neerja',
  'aditi',
  'lekha',
  'priya',
  'kajal',
  'susan',
  'karen',
  'moira',
  'tessa',
  'fiona',
  'victoria',
  'serena',
  'allison',
  'joanna',
  'salli',
  'kendra',
  'kimberly',
  'hazel',
  'catherine',
  'jenny',
  'aria',
  'sonia',
  'libby',
];

const MALE_HINTS = [
  'male',
  'man',
  'david',
  'mark',
  'ravi',
  'hemant',
  'prabhat',
  'rishi',
  'daniel',
  'george',
  'james',
  'guy',
  'alex',
  'fred',
];

function words(name: string): string[] {
  return name
    .toLowerCase()
    .split(/[^a-z]+/)
    .filter(Boolean);
}

export function isFemaleVoice(voice: VoiceLike): boolean {
  const parts = words(voice.name);
  if (parts.some((w) => FEMALE_HINTS.includes(w))) return true;
  if (parts.some((w) => MALE_HINTS.includes(w))) return false;
  return false;
}

const isEnIN = (v: VoiceLike) => v.lang.replace('_', '-').toLowerCase() === 'en-in';
const isEnglish = (v: VoiceLike) => v.lang.toLowerCase().startsWith('en');

export type VoiceReason = 'saved' | 'female-en-IN' | 'female-en' | 'en-IN' | 'en' | 'default';

export function pickVoice<T extends VoiceLike>(voices: T[], savedName?: string | null): { voice: T | null; reason: VoiceReason } {
  if (savedName) {
    const saved = voices.find((v) => v.name === savedName);
    if (saved) return { voice: saved, reason: 'saved' };
  }
  const steps: [VoiceReason, (v: T) => boolean][] = [
    ['female-en-IN', (v) => isEnIN(v) && isFemaleVoice(v)],
    ['female-en', (v) => isEnglish(v) && isFemaleVoice(v)],
    ['en-IN', isEnIN],
    ['en', isEnglish],
  ];
  for (const [reason, test] of steps) {
    const found = voices.find(test);
    if (found) return { voice: found, reason };
  }
  return { voice: null, reason: 'default' };
}

/** English voices for the picker, female ones first. */
export function englishVoices<T extends VoiceLike>(voices: T[]): T[] {
  return voices
    .filter(isEnglish)
    .sort(
      (a, b) =>
        Number(isFemaleVoice(b)) - Number(isFemaleVoice(a)) || Number(isEnIN(b)) - Number(isEnIN(a)) || a.name.localeCompare(b.name),
    );
}

export const voiceKey = (userId: string) => `hira-voice:${userId}`;

export function readVoice(userId: string): string | null {
  try {
    return window.localStorage.getItem(voiceKey(userId));
  } catch {
    return null;
  }
}

export function saveVoice(userId: string, name: string): void {
  try {
    window.localStorage.setItem(voiceKey(userId), name);
  } catch {
    /* private mode: kept for this page only */
  }
}

function synth(): SpeechSynthesis | null {
  return typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis : null;
}

export function availableVoices(): SpeechSynthesisVoice[] {
  const s = synth();
  return s && typeof s.getVoices === 'function' ? s.getVoices() : [];
}

/** Read counts aloud with the chosen voice. The text never holds names (the server builds it). */
export function speakText(text: string, voice: SpeechSynthesisVoice | null, onEnd?: () => void): boolean {
  const s = synth();
  if (!s) return false;
  s.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = voice?.lang || 'en-IN';
  if (voice) utterance.voice = voice;
  if (onEnd) utterance.onend = onEnd;
  s.speak(utterance);
  return true;
}

export function pauseSpeech(): void {
  const s = synth();
  if (s && typeof s.pause === 'function') s.pause();
}

export function resumeSpeech(): void {
  const s = synth();
  if (s && typeof s.resume === 'function') s.resume();
}

export function stopSpeech(): void {
  synth()?.cancel();
}
