/** Login and work time and payroll types (Prompt 3). Amounts are integer paise. */

export interface WorkTimeRow {
  date: string;
  employee: string;
  name: string;
  code: string;
  department: string;
  status: string;
  status_label: string;
  holiday: string;
  first_login: string | null;
  last_logout: string | null;
  check_in: string | null;
  check_out: string | null;
  hours: string;
  minutes: number;
  hours_from: '' | 'attendance' | 'logins';
  late: boolean;
  early: boolean;
  on_leave: boolean;
  half_day_leave: boolean;
  missing_checkout: boolean;
}

export interface WorkTime {
  from: string;
  to: string;
  scope: 'own' | 'team' | 'all';
  people: { id: string; name: string; code: string }[];
  departments: { id: string; name: string }[];
  statuses: { value: string; label: string }[];
  totals: { rows: number; present: number; absent: number; on_leave: number; late: number; early: number; hours: string };
  rows: WorkTimeRow[];
  truncated: boolean;
}

export interface PayPolicy {
  working_days_per_month: number;
  hours_per_day: string;
  overtime_enabled: boolean;
  overtime_multiplier: string;
}

export interface RatePreview {
  monthly_in_hand: number;
  monthly_text: string;
  daily_rate: number;
  hourly_rate: number;
  daily_text: string;
  hourly_text: string;
  policy: PayPolicy;
  explanation: string;
}

export interface PayStatus {
  set: boolean;
  monthly_in_hand: number | null;
  monthly_text: string;
  set_at: string | null;
}

export interface TeamPayRow {
  id: string;
  name: string;
  code: string;
  designation: string;
  joined_on: string;
  manager: string | null;
  pay: PayStatus;
}

export interface Correction {
  id: string;
  amount: number;
  amount_text: string;
  reason: string;
  status: 'pending' | 'approved' | 'rejected';
  status_label: string;
  requested_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
  employee?: string;
  month_label?: string;
  line?: string;
}

export interface PayDay {
  date: string;
  status: string;
  status_label: string;
  leave_type: string;
  unpaid: boolean;
  hours: string;
}

export interface PayrollLine {
  id: string;
  employee: { id: string; name: string; code: string; designation: string };
  month: string;
  pay_set: boolean;
  policy: PayPolicy;
  calendar_working_days: number;
  worked_days: string;
  paid_leave_days: string;
  unpaid_leave_days: string;
  holidays_days: string;
  absent_days: string;
  before_joining_days: string;
  upcoming_days: string;
  paid_days: string;
  lop_days: string;
  minutes_worked: number;
  hours_worked: string;
  overtime_minutes: number;
  approved_overtime_minutes: number;
  monthly: number | null;
  daily_rate: number | null;
  hourly_rate: number | null;
  lop: number | null;
  overtime: number | null;
  adjustment: number;
  adjustment_reason: string;
  net: number | null;
  corrections: Correction[];
  corrections_total: number;
  net_after_corrections: number | null;
  days?: PayDay[];
  month_label?: string;
  employer?: string;
  finalised?: boolean;
}

export interface PayrollRun {
  id: string;
  month: string;
  month_label: string;
  manager: string;
  status: 'draft' | 'finalised';
  status_label: string;
  finalised_by: string | null;
  finalised_at: string | null;
  month_ended: boolean;
  can_edit: boolean;
  can_finalise: boolean;
  finalise_blocker: string;
  totals: { net: number; lop_days: string; paid_days: string; minutes_worked: number };
  lines: PayrollLine[];
}

export interface PayrollOverview {
  month: string;
  month_label: string;
  reviewer: boolean;
  scope: 'own' | 'team' | 'all';
  runs: PayrollRun[];
  team: TeamPayRow[];
  corrections: Correction[];
  can_decide_corrections: boolean;
  has_payslips: boolean;
}

export interface PayrollMonth {
  month: string;
  label: string;
  status: string;
  people: number;
  cost: number;
  paid_days: number;
  lop_days: number;
  hours: number;
}

/** Indian digit grouping with paise: 4512345 -> "INR 45,123.45" (same as the server). */
export function rupees(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return '–';
  const sign = paise < 0 ? '-' : '';
  const abs = Math.abs(Math.trunc(paise));
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, '0');
  let digits = String(whole);
  if (digits.length > 3) {
    const tail = digits.slice(-3);
    let head = digits.slice(0, -3);
    const groups: string[] = [];
    while (head.length > 2) {
      groups.unshift(head.slice(-2));
      head = head.slice(0, -2);
    }
    if (head) groups.unshift(head);
    digits = `${groups.join(',')},${tail}`;
  }
  return `${sign}INR ${digits}.${frac}`;
}

export function hoursFromMinutes(minutes: number): string {
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}`;
}
