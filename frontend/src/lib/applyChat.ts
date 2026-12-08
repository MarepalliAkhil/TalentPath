/** Apply with HIRA (D-144..D-149): the conversation's API shapes. */
import { api } from './api';

export interface ChatChip {
  value: string;
  label: string;
}

export interface ChatLine {
  role: 'you' | 'hira';
  text: string;
  at: string;
  card?: 'review' | 'checklist' | 'fit' | 'submitted';
}

export interface ChatState {
  job: { slug: string; title: string };
  language: 'en' | 'hi' | 'te';
  stage: 'resume' | 'checklist' | 'fields' | 'fit' | 'review' | 'submitted';
  asking: {
    key: string;
    label: string;
    kind: string;
    input: 'text' | 'date' | 'roles' | 'resume' | 'none';
    optional: boolean;
    chips: ChatChip[];
  } | null;
  proposed: { key: string; chips: ChatChip[] } | null;
  checklist: { key: string; label: string; value: string }[];
  checklist_chips: ChatChip[];
  resume: { profile_filename: string | null; chips: ChatChip[] };
  fit_chips: ChatChip[];
  fit: { score: number; band: string; band_label: string; chips: { label: string; kind?: string }[]; raise_score: string[] } | null;
  review: {
    sections: { title: string; items: { key: string; label: string; value: string }[] }[];
    terms_version: string;
  } | null;
  submitted: { application: string; similar: { slug: string; title: string; band_label: string; location: string }[] } | null;
  progress: { done: number; total: number };
  mode: 'llm' | 'rules';
  ai: { available: boolean; consented: boolean };
  retention_days: number;
  draft_days: number;
  messages: ChatLine[];
}

export type ChatPayload = { text?: string; chip?: string; action?: 'back' | 'edit' | 'confirm_all' | 'drop'; key?: string };

const base = (slug: string) => `/apply-chat/jobs/${encodeURIComponent(slug)}`;

export const applyChat = {
  open: (slug: string, later?: string | null) => api<ChatState>(`${base(slug)}${later ? `?later=${encodeURIComponent(later)}` : ''}`),
  send: (slug: string, payload: ChatPayload) => api<ChatState>(`${base(slug)}/message`, { method: 'POST', body: payload }),
  resume: (slug: string, file: File) => {
    const form = new FormData();
    form.append('resume', file);
    return api<ChatState>(`${base(slug)}/resume`, { method: 'POST', form });
  },
  submit: (slug: string, body: { info_true: boolean; accept_terms: boolean }) =>
    api<ChatState>(`${base(slug)}/submit`, { method: 'POST', body }),
  later: (slug: string) => api<{ detail: string }>(`${base(slug)}/later`, { method: 'POST', body: {} }),
  deleteTranscript: (slug: string) => api<void>(`${base(slug)}/transcript`, { method: 'DELETE' }),
};

/** Browser speech recognition (Chrome, Edge, Safari); undefined where the browser has none. */
type Recognition = {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
};

export function speechRecognition(): (new () => Recognition) | undefined {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

export const SPEECH_LANG = { en: 'en-IN', hi: 'hi-IN', te: 'te-IN' } as const;
