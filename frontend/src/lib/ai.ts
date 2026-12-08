/**
 * HIRA AI (Prompt 8): status, consent, streaming chat and confirmation cards.
 * The server decides everything (role, tools, limits); this file only talks to it.
 */
import { ApiError, ensureCsrf, getCookie, refreshSession } from './api';
import type { HiraReply } from './types';

export interface AiConsent {
  accepted: boolean;
  version: string;
  accepted_at: string | null;
  notice: string;
}

export interface AiStatus {
  available: boolean;
  agents: string[];
  consent: AiConsent | null;
}

export interface AiProposal {
  id: string;
  tool: string;
  summary: string;
  status: 'pending' | 'done' | 'cancelled' | 'expired' | 'failed';
  approval: string;
  expires_at: string;
  result: { summary?: string } | null;
}

export type AiEvent =
  | { type: 'meta'; agent: string; ai: boolean }
  | { type: 'text'; delta: string }
  | { type: 'proposal'; proposal: AiProposal }
  | { type: 'done'; answer: string; agent: string; outcome: string; ai_generated: boolean; proposals?: AiProposal[] }
  | { type: 'basic'; reason: string; reply: HiraReply };

export interface AiSettings {
  enabled: boolean;
  agents: Record<string, boolean>;
  embeddings_enabled: boolean;
  per_user_daily_requests: number;
  global_daily_requests: number;
  monthly_budget_inr: string;
  timeout_seconds: number;
  retries: number;
  breaker_failures: number;
  breaker_cooldown_seconds: number;
  max_tool_calls: number;
  max_output_tokens: number;
  memory_turns: number;
  provider: string;
  chat_model: string;
  embed_provider: string;
  provider_key: 'set' | 'missing';
  budget_shutoff_month: string;
  updated_at: string | null;
}

export interface AiUsage {
  days: number;
  turns: number;
  by_outcome: Record<string, number>;
  by_agent: Record<string, number>;
  input_tokens: number;
  output_tokens: number;
  month_spend_inr: string;
  breaker_open: boolean;
  recent: { at: string; role: string; agent: string; outcome: string; tools: string[]; latency_ms: number; cost_inr: string }[];
}

const BASIC_KEY = 'hira-basic-mode';

/** "Use basic mode" is remembered in this browser only (a convenience, not a setting). */
export function readBasicMode(): boolean {
  try {
    return window.localStorage.getItem(BASIC_KEY) === '1';
  } catch {
    return false;
  }
}

export function writeBasicMode(on: boolean) {
  try {
    window.localStorage.setItem(BASIC_KEY, on ? '1' : '0');
  } catch {
    // storage unavailable: the toggle still works for this visit
  }
}

function parseEvents(chunk: string): AiEvent[] {
  return chunk
    .split('\n')
    .filter((line) => line.startsWith('data: '))
    .map((line) => JSON.parse(line.slice(6)) as AiEvent);
}

/**
 * Send one question and read the answer as it streams. Resolves 'consent' when the person has not
 * accepted the AI notice yet (HTTP 428), otherwise 'ok' after the last event.
 */
export async function streamChat(message: string, onEvent: (event: AiEvent) => void, retry = true): Promise<'ok' | 'consent'> {
  await ensureCsrf();
  const response = await fetch('/api/ai/chat', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') ?? '' },
    body: JSON.stringify({ message }),
  });
  if (response.status === 401 && retry && (await refreshSession())) return streamChat(message, onEvent, false);
  if (response.status === 428) return 'consent';
  if (!response.ok) {
    let data: unknown = null;
    try {
      data = JSON.parse(await response.text());
    } catch {
      data = null;
    }
    throw new ApiError(response.status, data);
  }
  const reader = response.body?.getReader();
  if (!reader) {
    // No streaming support: the whole answer at once.
    for (const part of (await response.text()).split('\n\n')) parseEvents(part).forEach(onEvent);
    return 'ok';
  }
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut = buffer.indexOf('\n\n');
    while (cut >= 0) {
      parseEvents(buffer.slice(0, cut)).forEach(onEvent);
      buffer = buffer.slice(cut + 2);
      cut = buffer.indexOf('\n\n');
    }
  }
  if (buffer.trim()) parseEvents(buffer).forEach(onEvent);
  return 'ok';
}

// ---------------------------------------------------------------- Prompt 9: career coach and copilot
export interface BiasFlag {
  field?: string;
  term: string;
  start: number;
  end: number;
  category: 'gendered' | 'age' | 'exclusionary';
  category_label: string;
  suggestion: string;
  why: string;
}

export interface JobDescriptionDraft {
  title: string;
  description: string;
  about_team: string;
  responsibilities: string[];
  required_qualifications: string[];
  preferred_qualifications: string[];
  benefits: string[];
  bias_flags: BiasFlag[];
  ai_generated: boolean;
}

export interface CandidateSummary {
  application_id: string;
  candidate: string;
  summary: string;
  strengths: { skill: string; evidence: string }[];
  gaps: string[];
  experience_years: number | null;
  ai_generated: boolean;
  note: string;
}

export interface MessageDraft {
  kind: string;
  subject: string;
  body: string;
  ai_generated: boolean;
}

export interface KitQuestion {
  text: string;
  skill: string;
  look_for: string[];
}

export interface InterviewKit {
  round_id: string;
  round: string;
  exists: boolean;
  questions: KitQuestion[];
  rubric: { criterion: string; look_for: string[]; levels: Record<string, string> }[];
  source: string;
  status: string;
  updated_at: string | null;
}

export interface ResumeFeedback {
  job: { id: string; title: string; slug: string; band?: string };
  source: 'profile' | 'application' | 'none';
  matched: string[];
  missing_required: string[];
  missing_nice: string[];
  weak_bullets: { line: string; issues: string[]; suggestion: string }[];
  tips: string[];
  note: string;
}

export interface PracticeFeedback {
  question: string;
  score: number;
  strengths: string[];
  gaps: string[];
  model_outline: string[];
  note?: string;
}

export interface Practice {
  id: string;
  job: { id: string | null; title: string };
  round_type: 'technical' | 'hr' | 'behavioural';
  status: 'active' | 'done' | 'abandoned';
  total: number;
  answered: number;
  question: { index: number; text: string } | null;
  feedback: PracticeFeedback[];
  summary: { practice_average: number; out_of: number; best_question: string; work_on: string[]; next_steps: string[] } | null;
  practice_only: string;
  created_at: string;
}

export interface PracticeList {
  results: { id: string; job_title: string; round_type: string; status: string; created_at: string }[];
  jobs: { id: string; title: string; applied: boolean }[];
  round_types: string[];
}

export interface InterviewPrep {
  rounds: {
    job: string;
    round: string;
    stage: string;
    duration_minutes: number;
    mode: string;
    when: string;
    what_to_expect: string;
    how_to_prepare: string[];
    practice_link: string;
  }[];
  general: string[];
}
