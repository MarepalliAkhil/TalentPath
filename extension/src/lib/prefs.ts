/** D-178: the person's notification settings, kept on the server (the profile edits the same ones). */

export interface Prefs {
  quiet_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  digest_time: string;
  time_zone: string;
  desktop_types: Record<string, boolean>;
  type_labels: Record<string, string>;
  in_quiet_hours?: boolean;
}

export const TYPE_LABELS: Record<string, string> = {
  applications: 'New applications and stage changes',
  interviews: 'Interviews and HR rounds',
  messages: 'Messages',
  approvals: 'Leave, attendance and document approvals',
  onboarding: 'Onboarding',
  payroll: 'Payslips and payroll',
  system: 'Account and system',
};

export const DEFAULT_PREFS: Prefs = {
  // D-182: off until the person switches it on (on by default it hid every evening notification).
  quiet_enabled: false,
  quiet_start: '21:00',
  quiet_end: '08:00',
  digest_time: '08:30',
  time_zone: 'Asia/Kolkata',
  desktop_types: Object.fromEntries(Object.keys(TYPE_LABELS).map((k) => [k, true])),
  type_labels: TYPE_LABELS,
};

/** "3 new applications", "1 message": the same words as the server's Morning summary. */
export const GROUP_WORDS: Record<string, [string, string]> = {
  applications: ['new application', 'new applications'],
  interviews: ['interview update', 'interview updates'],
  messages: ['message', 'messages'],
  approvals: ['approval waiting', 'approvals waiting'],
  onboarding: ['onboarding update', 'onboarding updates'],
  payroll: ['payroll update', 'payroll updates'],
  system: ['other update', 'other updates'],
};

export function countLabel(group: string, n: number): string {
  const [one, many] = GROUP_WORDS[group] ?? GROUP_WORDS.system;
  return `${n} ${n === 1 ? one : many}`;
}

export const TIME_ZONES = [
  'Asia/Kolkata',
  'Asia/Dubai',
  'Asia/Singapore',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'America/Chicago',
  'America/Los_Angeles',
  'Australia/Sydney',
  'UTC',
];
