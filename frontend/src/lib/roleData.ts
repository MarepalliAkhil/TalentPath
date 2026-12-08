import type { Role } from './policy';
import { rupees, type AnomalyFlag, type PayrollLine } from './payroll';
import type { ProfileData } from './types';

/* Data helpers behind the role sections (UI Part 2): pure functions, no requests. */

// ---------------------------------------------------------------- profile
export interface CheckItem {
  label: string;
  done: boolean;
}

/** What makes a profile complete, for this role. The ring shows the share that is done. */
export function profileChecklist(p: ProfileData, role: Role | undefined): CheckItem[] {
  const resumeRoles = role === 'candidate' || role === 'employee';
  const items: CheckItem[] = [
    { label: 'Profile photo', done: p.has_photo },
    { label: 'Headline', done: Boolean(p.headline.trim()) },
    { label: 'Location', done: Boolean(p.location_text.trim()) },
    { label: 'Phone', done: Boolean(p.phone.trim()) },
    { label: 'A LinkedIn, GitHub or portfolio link', done: Boolean(p.linkedin_url || p.github_url || p.portfolio_url) },
    { label: 'At least three skills', done: p.skills.length >= 3 },
    { label: 'Date of birth', done: Boolean(p.date_of_birth) },
  ];
  if (resumeRoles) {
    items.push({ label: 'Education', done: p.education.length > 0 });
    items.push({ label: 'Resume', done: p.resume_versions.length > 0 });
  }
  return items;
}

// ---------------------------------------------------------------- payslip
/** HIRA's plain-words reading of a payslip, worked out from its own numbers (no AI call). */
export function payslipExplanation(s: PayrollLine): string[] {
  const out: string[] = [];
  if (s.monthly === null) return ['Your monthly pay has not been set yet, so there is nothing to explain.'];
  out.push(`Your monthly in-hand pay is ${rupees(s.monthly)}.`);
  const lop = Number(s.lop_days);
  if (lop > 0) {
    const parts = [
      Number(s.unpaid_leave_days) > 0 && `${s.unpaid_leave_days} unpaid leave`,
      Number(s.absent_days) > 0 && `${s.absent_days} unexplained absence`,
      Number(s.before_joining_days) > 0 && `${s.before_joining_days} before joining`,
    ].filter(Boolean);
    out.push(
      `You had ${s.lop_days} loss-of-pay days${parts.length ? ` (${parts.join(', ')})` : ''}, so ${rupees(s.lop)} was deducted: monthly pay × ${s.lop_days} ÷ ${s.policy.working_days_per_month} working days.`,
    );
  } else {
    out.push('You had no loss-of-pay days, so nothing was deducted for attendance.');
  }
  if (s.policy.overtime_enabled && s.overtime) out.push(`Approved overtime added ${rupees(s.overtime)}.`);
  if (s.adjustment) out.push(`Your manager made an adjustment of ${rupees(s.adjustment)}: ${s.adjustment_reason}.`);
  if (s.bonus && s.bonus_rule)
    out.push(
      `A performance bonus of ${rupees(s.bonus)}: rating ${s.bonus_rule.rating} in ${s.bonus_rule.cycle}, ${s.bonus_rule.percent} % of monthly pay.`,
    );
  out.push(
    `That makes your net pay ${rupees(s.corrections_total ? s.net_after_corrections : s.net)}${s.corrections_total ? ' after approved corrections' : ''}.`,
  );
  return out;
}

// ---------------------------------------------------------------- admin
export type Severity = 'High' | 'Medium' | 'Low';
const FLAG_SEVERITY: Record<string, Severity> = {
  shared_bank_account: 'High',
  exited_employee: 'High',
  pay_change: 'Medium',
  bonus_without_review: 'Medium',
  adjustment_without_reason: 'Medium',
  overtime_outlier: 'Low',
};
export interface Anomaly {
  key: string;
  severity: Severity;
  title: string;
  detail: string;
  to: string;
}

export function anomaliesFrom(flags: AnomalyFlag[], emails: Record<string, number> | undefined): Anomaly[] {
  const out: Anomaly[] = flags
    .filter((f) => f.status === 'open')
    .map((f) => ({ key: f.id, severity: FLAG_SEVERITY[f.code] ?? 'Medium', title: f.label, detail: f.message, to: '/payroll' }));
  if (emails?.failed)
    out.push({
      key: 'emails-failed',
      severity: 'Medium',
      title: `${emails.failed} ${emails.failed === 1 ? 'email' : 'emails'} failed to send`,
      detail: 'Open the email log to see why.',
      to: '/admin/outbox',
    });
  if (emails?.held)
    out.push({
      key: 'emails-held',
      severity: 'Low',
      title: `${emails.held} ${emails.held === 1 ? 'email is' : 'emails are'} held`,
      detail: 'Held by the allowlist or a sending limit.',
      to: '/admin/outbox',
    });
  const rank = { High: 0, Medium: 1, Low: 2 };
  return out.sort((a, b) => rank[a.severity] - rank[b.severity]);
}
