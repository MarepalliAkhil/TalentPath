/** Prompt 11: goals, quarterly reviews, manager insights and the admin audit reports. */

export interface Cycle {
  id: string;
  name: string;
  starts_on: string;
  ends_on: string;
  self_review_due: string;
  manager_review_due: string;
  status: 'open' | 'closed';
}

export interface Goal {
  id: string;
  employee: string;
  cycle: string;
  title: string;
  measure: string;
  target: string;
  weight: number;
  due_on: string;
  progress: number;
  progress_note: string;
}

export type ReviewStatus = 'not_started' | 'self_done' | 'manager_done' | 'returned' | 'approved';

export interface ManagerPart {
  ratings: Record<string, { rating: number; comment: string }>;
  overall_rating: number | null;
  final_rating: number | null;
  rating: number | null;
  comment: string;
  comment_ai_drafted: boolean;
  manager: string | null;
  submitted_at: string | null;
  approved_by: string | null;
  approved_at: string | null;
  notes?: string;
  hr_note?: string;
  returned_reason?: string;
}

export interface Review {
  id: string;
  cycle: Cycle;
  employee: { id: string; name: string; code: string; designation: string };
  status: ReviewStatus;
  status_label: string;
  self_review: string;
  self_submitted_at: string | null;
  goals: Goal[];
  weights_total: number;
  can_self_review: boolean;
  can_manager_review: boolean;
  can_approve: boolean;
  manager_part: ManagerPart | null;
}

export interface ReviewRow {
  id: string;
  employee: { id: string; name: string };
  cycle: string;
  status: ReviewStatus;
  status_label: string;
  goals: number;
  weights_total: number;
  progress: number;
}

export interface PerformanceOverview {
  cycles: Cycle[];
  cycle: Cycle | null;
  mine: Review | null;
  team: ReviewRow[];
  hr_queue: ReviewRow[];
  is_hr: boolean;
}

export interface GoalDraft {
  title: string;
  measure: string;
  target: string;
  weight: number;
  due_on: string;
}

export interface ReportInfo {
  id: string;
  title: string;
  explain: string;
  params: { name: string; label: string; kind: 'int' | 'month' }[];
}

export interface ReportResult {
  report: string;
  title: string;
  explain: string;
  params: Record<string, string | number>;
  columns: string[];
  rows: (string | number)[][];
  team_size: number;
}

export interface Signal {
  code: string;
  label: string;
  value: string;
  usual_range: string;
  outside: boolean;
}

export interface AdminReportInfo {
  id: string;
  title: string;
  takes_days: boolean;
}

export interface AdminReportResult {
  report: string;
  title: string;
  columns: string[];
  rows: (string | number)[][];
  count: number;
}
