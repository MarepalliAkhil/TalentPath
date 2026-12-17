/** D-175, D-178: message threads (candidate and hiring team, two employees, or a direct message from admin). */

export type DeliveryStatus = 'queued' | 'sent' | 'delivered' | 'opened' | 'failed' | 'bounced' | 'received' | 'in_app';

export interface ThreadMessage {
  id: string;
  author: string;
  mine: boolean;
  body: string;
  channel: 'web' | 'extension' | 'email';
  direction: 'outgoing' | 'incoming';
  status: DeliveryStatus;
  status_label: string;
  attachments: { name: string; type: string; size: number; accepted: boolean; reason: string; url?: string }[];
  /** An email reply as it arrived (staff only; "" otherwise). */
  original: string;
  created_at: string;
}

export interface ThreadSummary {
  id: string;
  kind: 'candidate' | 'employee' | 'direct';
  subject: string;
  with: string;
  job: { id: string; title: string } | null;
  application_id: string | null;
  reference: string | null;
  last_message_at: string | null;
  preview: string;
  last_from: string;
  unread: boolean;
  link: string;
}

export interface ThreadDetail extends ThreadSummary {
  messages: ThreadMessage[];
  reply_by_email: boolean;
  /** Admin reading a conversation they are not part of: read only. */
  audit_view: boolean;
  can_reply: boolean;
  /** The person's address bounced or opted out of non-essential emails. */
  email_warning: string;
}

export interface ThreadList {
  results: ThreadSummary[];
  unread: number;
  can_start: boolean;
  /** Admin: ?audit=1 lists every conversation, read only. */
  audit?: boolean;
}

export interface Recipient {
  key: string;
  type: 'candidate' | 'employee';
  label: string;
  detail: string;
}

export interface MessageDraft {
  body: string;
  ai_generated: boolean;
  template: string;
  sent: false;
  /** D-183: the template's subject (a new conversation uses it). */
  subject?: string;
  /** D-183: what the last incoming message asked for (reschedule, salary, document, ...). */
  intent?: string;
  /** D-183: facts to fill before sending, such as "[confirm interview time]". */
  placeholders?: string[];
}

/** D-183: "[confirm interview time]"-style gaps (not "[first name]", filled in when sent). */
export const FILL_RE = /\[(?!first name\])[^[\]\n]{2,60}\]/g;

export function gaps(text: string): string[] {
  return Array.from(new Set(text.match(FILL_RE) ?? []));
}

/** D-185: Devanagari or Telugu script: offer "Translate to English" for reading. */
export function looksNonEnglish(text: string): boolean {
  return /\p{Script=Devanagari}|\p{Script=Telugu}/u.test(text);
}

export interface TranslationInfo {
  available: boolean;
  reason: string;
  languages: { code: 'en' | 'hi' | 'te'; label: string }[];
}

export function threadsUrl(filter?: { application?: string; employee?: string; audit?: boolean }): string {
  const params = new URLSearchParams();
  if (filter?.audit) params.set('audit', '1');
  if (filter?.application) params.set('application', filter.application);
  if (filter?.employee) params.set('employee', filter.employee);
  const query = params.toString();
  return `/messages/threads${query ? `?${query}` : ''}`;
}

export const STATUS_TONE: Record<DeliveryStatus, string> = {
  queued: 'text-muted',
  sent: 'text-muted',
  delivered: 'text-success',
  opened: 'text-success',
  failed: 'text-danger',
  bounced: 'text-danger',
  received: 'text-muted',
  in_app: 'text-muted',
};
