import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import type { Section } from './growth';
import { canAct, type Role } from './policy';

/** GET /api/dashboard/home (D-164): one role's dashboard, read only and scoped like the full pages. */
export interface Kpi {
  key: string;
  label: string;
  value: number;
  /** The same count for the seven days before (null for a snapshot such as "open jobs"). */
  previous: number | null;
  link: string;
}

export interface NeedItem {
  id: string;
  kind: string;
  target: string;
  title: string;
  detail: string;
  link: string;
  meta: { warnings?: string[]; task_kind?: string; [key: string]: unknown };
}

export interface Activity {
  id: string;
  at: string;
  title: string;
  link: string;
}

export interface DashboardData {
  role: Role;
  today: string;
  kpis: Kpi[];
  needs: NeedItem[];
  charts: Section[];
  recent: Activity[];
  extra: Record<string, unknown>;
}

export const DASHBOARD_KEY = ['dashboard-home'] as const;

/** The signed-in person's dashboard data; refreshed by live events (lib/live.ts) and every two minutes. */
export function useDashboard() {
  return useQuery({
    queryKey: DASHBOARD_KEY,
    queryFn: () => api<DashboardData>('/dashboard/home'),
    staleTime: 30_000,
    refetchInterval: 120_000,
  });
}

/** What a reason field asks for, and its minimum length (the same as the server's rule). */
export interface ReasonField {
  label: string;
  min: number;
  /** A fixed list (the rejection reasons) instead of free text. */
  choices?: { value: string; label: string }[];
  /** Also ask for a due date (documents allowed after joining). */
  dueDate?: boolean;
}

export interface InlineAction {
  key: string;
  label: string;
  /** shared/policy.json action the endpoint checks: a role without it never sees the button. */
  policy: string;
  /** The "Are you sure?" question. */
  confirm: (item: NeedItem) => string;
  okLabel?: string;
  danger?: boolean;
  reason?: ReasonField;
  /** Show only for some items (for example tasks that need no upload). */
  when?: (item: NeedItem) => boolean;
  request: (item: NeedItem, input: { reason: string; due: string }) => { path: string; body: Record<string, unknown> };
}

export const REJECTION_REASONS = [
  { value: 'skills_gap', label: 'Required skills not shown' },
  { value: 'experience_gap', label: 'Experience below what the role needs' },
  { value: 'stronger_fit', label: 'Other candidates were a closer fit' },
  { value: 'role_filled', label: 'Role filled or closed' },
  { value: 'other', label: 'Other' },
];

const move = (status: string) => (item: NeedItem, input: { reason: string }) => ({
  path: `/applications/${item.target}/status`,
  body: { status, confirm: true, ...(status === 'rejected' ? { reason: input.reason } : {}) },
});

/**
 * The inline buttons of "Needs you", per item kind. Each one calls the same endpoint as the full page, with
 * the same confirmation; the server checks everything again.
 */
export const ACTIONS: Record<string, InlineAction[]> = {
  new_applicant: [
    {
      key: 'shortlist',
      label: 'Shortlist',
      policy: 'applications.status',
      confirm: (i) => `Shortlist ${i.title}?`,
      okLabel: 'OK, shortlist',
      request: move('shortlisted'),
    },
    {
      key: 'reject',
      label: 'Reject',
      policy: 'applications.status',
      danger: true,
      confirm: (i) => `Reject ${i.title}?`,
      okLabel: 'OK, reject',
      reason: { label: 'Reason (not shown to the candidate)', min: 1, choices: REJECTION_REASONS },
      request: move('rejected'),
    },
  ],
  schedule_interview: [
    {
      key: 'propose',
      label: 'Let HIRA offer slots',
      policy: 'interviews.propose',
      confirm: (i) => `Ask HIRA to offer interview slots to ${i.title}?`,
      request: (i) => ({ path: `/applications/${i.target}/interviews/propose`, body: {} }),
    },
  ],
  schedule_hr_round: [
    {
      key: 'propose',
      label: 'Let HIRA offer HR round slots',
      policy: 'interviews.propose',
      confirm: (i) => `Ask HIRA to offer HR round slots to ${i.title}?`,
      request: (i) => ({ path: `/applications/${i.target}/interviews/propose`, body: {} }),
    },
  ],
  send_to_hr: [
    {
      key: 'send',
      label: 'Send to HR',
      policy: 'applications.status',
      confirm: (i) => `Send ${i.title} to HR as selected?`,
      okLabel: 'OK, send to HR',
      request: move('selected'),
    },
  ],
  offer_approval: [
    {
      key: 'approve',
      label: 'Approve offer',
      policy: 'offers.approve',
      confirm: (i) => `Approve the offer for ${i.title}?`,
      okLabel: 'OK, approve',
      request: (i) => ({ path: `/offers/${i.target}/approve`, body: {} }),
    },
    {
      key: 'reject',
      label: 'Request changes',
      policy: 'offers.reject',
      danger: true,
      confirm: (i) => `Send the offer for ${i.title} back for changes?`,
      reason: { label: 'What should change', min: 10 },
      request: (i, { reason }) => ({ path: `/offers/${i.target}/reject`, body: { reason } }),
    },
  ],
  document_review: [
    {
      key: 'approve',
      label: 'Approve',
      policy: 'onboarding.review',
      confirm: (i) => `Approve ${String(i.meta.document ?? 'this document')} for ${i.title}?`,
      okLabel: 'OK, approve',
      request: (i) => ({ path: `/onboarding/documents/${i.target}/review`, body: { decision: 'approve', confirm: true } }),
    },
    {
      key: 'reupload',
      label: 'Ask to re-upload',
      policy: 'onboarding.review',
      danger: true,
      confirm: (i) => `Ask ${i.title} to upload ${String(i.meta.document ?? 'this document')} again?`,
      reason: { label: 'What to fix (emailed to the candidate)', min: 10 },
      request: (i, { reason }) => ({
        path: `/onboarding/documents/${i.target}/review`,
        body: { decision: 'reupload', reason, confirm: true },
      }),
    },
    {
      key: 'excuse',
      label: 'Will submit after joining',
      policy: 'onboarding.review',
      confirm: (i) => `Allow ${i.title} to submit ${String(i.meta.document ?? 'this document')} after joining?`,
      reason: { label: 'Reason', min: 10, dueDate: true },
      request: (i, { reason, due }) => ({
        path: `/onboarding/documents/${i.target}/review`,
        body: { decision: 'excuse', reason, due_on: due, confirm: true },
      }),
    },
  ],
  complete_onboarding: [
    {
      key: 'complete',
      label: 'Complete onboarding',
      policy: 'onboarding.complete',
      confirm: (i) => `Complete onboarding for ${i.title}? This creates their employee record and changes their sign-in to Employee.`,
      okLabel: 'OK, complete',
      request: (i) => ({ path: `/applications/${i.target}/onboarding/complete`, body: { confirm: true } }),
    },
  ],
  leave: [
    {
      key: 'approve',
      label: 'Approve',
      policy: 'leave.approve',
      confirm: (i) => `Approve leave for ${i.title}?`,
      okLabel: 'OK, approve',
      request: (i) => ({ path: `/leave/requests/${i.target}/approve`, body: { note: '' } }),
    },
    {
      key: 'reject',
      label: 'Reject',
      policy: 'leave.approve',
      danger: true,
      confirm: (i) => `Reject leave for ${i.title}?`,
      reason: { label: 'Tell them why', min: 5 },
      request: (i, { reason }) => ({ path: `/leave/requests/${i.target}/reject`, body: { note: reason } }),
    },
  ],
  regularisation: [
    {
      key: 'approve',
      label: 'Approve',
      policy: 'attendance.approve',
      confirm: (i) => `Approve the attendance correction for ${i.title}?`,
      okLabel: 'OK, approve',
      request: (i) => ({ path: `/attendance/regularisations/${i.target}/decide`, body: { decision: 'approve' } }),
    },
    {
      key: 'reject',
      label: 'Reject',
      policy: 'attendance.approve',
      danger: true,
      confirm: (i) => `Reject the attendance correction for ${i.title}?`,
      reason: { label: 'Say why', min: 5 },
      request: (i, { reason }) => ({
        path: `/attendance/regularisations/${i.target}/decide`,
        body: { decision: 'reject', note: reason },
      }),
    },
  ],
  payroll_finalise: [
    {
      key: 'finalise',
      label: 'Finalise and lock',
      policy: 'payroll.finalise',
      confirm: (i) => `Finalise and lock ${i.title}? Payslips appear for everyone in it and the run can no longer be edited.`,
      okLabel: 'OK, finalise',
      request: (i) => ({ path: `/payroll/runs/${i.target}/finalise`, body: { confirm: true } }),
    },
  ],
  onboarding_task: [
    {
      key: 'done',
      label: 'Mark done',
      policy: 'onboarding.task',
      confirm: (i) => `Mark "${i.title}" as done?`,
      when: (i) => i.meta.task_kind === 'task',
      request: (i) => ({ path: `/onboarding/tasks/${i.target}/complete`, body: {} }),
    },
  ],
};

/** The buttons a role may use on one item: denied actions are never shown. */
export function actionsFor(item: NeedItem, role: Role): InlineAction[] {
  return (ACTIONS[item.kind] ?? []).filter((a) => canAct(a.policy, role) && (!a.when || a.when(item)));
}

/** "▲ 3 vs last week" in words; null when there is no week-ago number. */
export function changeText(kpi: Kpi): { text: string; direction: 'up' | 'down' | 'same' } | null {
  if (kpi.previous === null || kpi.previous === undefined) return null;
  const diff = kpi.value - kpi.previous;
  if (diff === 0) return { text: 'Same as last week', direction: 'same' };
  return { text: `${diff > 0 ? 'Up' : 'Down'} ${Math.abs(diff)} on last week`, direction: diff > 0 ? 'up' : 'down' };
}

const DISMISS = (userId: string, day: string) => `hira-card:${userId}:${day}`;

export function briefingDismissed(userId: string, day: string): boolean {
  try {
    return window.localStorage.getItem(DISMISS(userId, day)) === '1';
  } catch {
    return false;
  }
}

export function dismissBriefing(userId: string, day: string): void {
  try {
    window.localStorage.setItem(DISMISS(userId, day), '1');
  } catch {
    /* private mode: the card simply shows again */
  }
}

export function greeting(now: Date = new Date()): string {
  const h = now.getHours();
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

/** Counts only, never names: safe to read aloud. Used when HIRA's server briefing is not for this role. */
export function localBriefing(data: DashboardData): string {
  const n = data.needs.length;
  const lead = data.kpis
    .filter((k) => k.value > 0)
    .slice(0, 2)
    .map((k) => `${k.label.toLowerCase()}: ${k.value}`)
    .join(', ');
  const needs = n ? `${n} item${n === 1 ? ' needs' : 's need'} you.` : 'Nothing needs you right now.';
  return lead ? `Here is your day. ${lead[0].toUpperCase()}${lead.slice(1)}. ${needs}` : `Here is your day. ${needs}`;
}
