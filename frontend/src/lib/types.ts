import type { Role } from './policy';
import type { HrCard } from './hr';

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  role_label: string;
  dashboard: string;
  is_active: boolean;
  /** Prompt 8: where the person is (Applied ... Active employee, Exited); the role stays the permissions. */
  lifecycle_status?: string;
  lifecycle_label?: string;
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface SkillRef {
  id: string;
  name: string;
  slug: string;
}

export interface Seo {
  title: string;
  description: string;
  canonical: string;
  json_ld: Record<string, unknown>;
}

export interface PublicJob {
  slug: string;
  title: string;
  department: { name: string; slug: string };
  location: { name: string; slug: string; country: string };
  level: string;
  work_mode: 'onsite' | 'hybrid' | 'remote';
  work_mode_label: string;
  employment_type: string;
  employment_type_label: string;
  openings: number;
  published_at: string | null;
  required_skills: SkillRef[];
  nice_to_have_skills: SkillRef[];
  excerpt: string;
  company: CompanyBrief | Company | null;
  ctc: CtcRange | null;
  description?: string;
  about_team?: string;
  responsibilities?: string[];
  required_qualifications?: string[];
  preferred_qualifications?: string[];
  benefits?: string[];
  hiring_process?: { step: string; detail: string }[];
  screening_question_count?: number;
  seo?: Seo;
}

export interface Ref {
  id: string;
  name: string;
}

export interface StaffJob {
  id: string;
  slug: string;
  title: string;
  department: Ref;
  location: Ref;
  level: Ref;
  work_mode: string;
  work_mode_label: string;
  employment_type: string;
  description: string;
  required_skills: SkillRef[];
  nice_to_have_skills: SkillRef[];
  openings: number;
  status: 'draft' | 'open' | 'closed';
  status_label: string;
  created_by: Ref;
  hiring_manager: Ref | null;
  /** D-165: the job's recruiter (its owner), HR contact and interview panel. */
  recruiter?: Ref;
  hr_contact?: Ref | null;
  interview_panel?: Ref[];
  blind_screening: boolean;
  reveal_stage: 'technical' | 'offer';
  audience?: 'both' | 'external' | 'internal';
  audience_label?: string;
  company?: CompanyBrief | null;
  about_team?: string;
  responsibilities?: string[];
  required_qualifications?: string[];
  preferred_qualifications?: string[];
  benefits?: string[];
  ctc_min_lpa?: number | null;
  ctc_max_lpa?: number | null;
  screening_questions?: ScreeningQuestion[];
  application_count: number | null;
  created_at: string;
  updated_at: string;
  published_at: string | null;
}

export interface AppEvent {
  to_status: string;
  label: string;
  at: string;
}

export interface CandidateApplication {
  id: string;
  /** Readable reference such as APP-2026-48213 (D-172); never used to look an application up. */
  reference?: string;
  status: string;
  status_label: string;
  created_at: string;
  updated_at: string;
  resume_filename: string;
  can_withdraw: boolean;
  job: { slug: string; title: string; department: string; location: string; is_open: boolean };
  cover_note?: string;
  events?: AppEvent[];
  /** Prompt 2: the assignment window and link (never a score), and whether documents are due. */
  assignment?: CandidateAssignment | null;
  onboarding?: boolean;
}

export interface CandidateAssignment {
  state: 'before' | 'open' | 'in_progress' | 'submitted' | 'missed' | 'closed';
  window_start: string;
  window_end: string;
  window_label: string;
  duration_minutes: number;
  submitted_at: string | null;
  link: string | null;
}

export type Band = 'strong' | 'good' | 'partial' | 'low';

export interface FitChip {
  kind: 'positive' | 'gap' | 'bonus' | 'info';
  label: string;
}

export interface Fit {
  score: number;
  band: Band;
  band_label: string;
  version: number;
  computed_at: string;
  explanation: {
    chips: FitChip[];
    raise_score: string[];
    breakdown: { component: string; weight: number; points: number }[];
    matched_required: number;
    required_total: number;
    matched_nice: number;
    nice_total: number;
    strong_evidence: number;
    experience_years: number | null;
    min_years: number;
  };
}

export interface NoteItem {
  id: string;
  kind: 'note' | 'vote' | 'candidate_message';
  vote: 'up' | 'down' | null;
  stage: string;
  body: string;
  author: string;
  author_role: string;
  created_at: string;
}

export interface StaffApplication {
  id: string;
  /** Readable reference such as APP-2026-48213 (D-172); never used to look an application up. */
  reference?: string;
  status: string;
  status_label: string;
  created_at: string;
  updated_at: string;
  resume_filename: string | null;
  blind: boolean;
  /** While blind every identity field is null and only `code` is set. */
  candidate: {
    id: string | null;
    code: string;
    full_name: string | null;
    email: string | null;
    headline: string | null;
    location: string | null;
  };
  job: { id: string; title: string; slug: string };
  allowed_transitions: string[];
  /** Every one-button action this person can take now (Prompt 2). `via` ones have their own form. */
  actions: StageAction[];
  /** Who runs the current stage: the job's recruiter until Selected, HR after. */
  stage_owner: 'recruiter' | 'hr' | null;
  fit: Fit | null;
  skills: { slug: string; name: string; section: string }[];
  rejection_reason?: string;
  cover_note?: string;
  resume_text?: string;
  rejection_note?: string;
  events?: (AppEvent & { reason?: string })[];
  evidence?: { slug: string; name: string; section: string; snippet: string }[];
  notes?: NoteItem[];
  revealed?: { at: string; reason: string } | null;
  reveal_stage?: string;
  candidate_details?: CandidateDetails | null;
  source?: string;
  source_label?: string;
}

export interface StageAction {
  status: string;
  label: string;
  via: boolean;
}

export interface BoardColumn {
  status: string;
  label: string;
  drop_target: boolean;
  note: string;
  cards: StaffApplication[];
}

export interface BoardJob {
  id: string;
  title: string;
  status: string;
  blind_screening: boolean;
  reveal_stage: string;
}

export interface Board {
  job: BoardJob;
  can_move: boolean;
  can_note: boolean;
  transitions: Record<string, string[]>;
  rejection_reasons: { value: string; label: string }[];
  columns: BoardColumn[];
}

export interface HiraReply {
  intent: string;
  answer: string;
  chips: string[];
  jobs: PublicJob[];
  applications: { id: string; title: string; status: string; status_label: string }[];
  action: { type: 'message_recruiter' } | null;
  link: string | null;
  needs_sign_in: boolean;
  /** Week 3B: HR answers for employees (balances, leave confirmation, holidays...). */
  card?: HrCard | null;
}

export interface FairnessResult {
  applications: number;
  variants: number;
  changes: number;
  passed: boolean;
  summary: string;
  examples: { application: string; variant: string; original: number; variant_score: number }[];
  changed_fields: string[];
}

export interface NotificationItem {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface EmailItem {
  id: string;
  to_email: string;
  kind: string;
  subject: string;
  body: string;
  attachment?: { name: string; content_type: string; content: string } | null;
  created_at: string;
  status?: 'queued' | 'sent' | 'held' | 'failed';
  status_label?: string;
  provider?: string;
  attempts?: number;
  last_error?: string;
  hold_reason?: string;
  sent_at?: string | null;
  /** D-178: Sent, Delivered, Opened (approximate), Clicked, Bounced, from the provider's events. */
  timeline?: { event: string; label: string; at: string; note?: string }[];
  waiting_for_quiet_hours?: boolean;
}

export interface AuditEntry {
  id: string;
  action: string;
  actor: string | null;
  target_type: string;
  target_id: string;
  ip_address: string | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface Department {
  id: string;
  name: string;
  slug: string;
}
export interface Location {
  id: string;
  name: string;
  slug: string;
  country: string;
}
export interface Level {
  id: string;
  name: string;
  rank: number;
}
export interface Skill {
  id: string;
  name: string;
  slug: string;
  kind: 'tech' | 'non_tech';
  category: string;
  synonyms: string[];
}

// ---------------------------------------------------------------- prompt 1: profiles, admin
export interface EducationRow {
  qualification: string;
  college: string;
  branch: string;
  year: string;
  score: string;
}

export interface ExperienceRow {
  company: string;
  title: string;
  start: string;
  end: string;
  responsibilities: string;
}

export interface EmployeeRecord {
  id: string;
  code: string;
  designation: string;
  department: string;
  department_id?: string;
  location: string;
  joined_on: string;
  manager: Ref | null;
  company: Ref | null;
}

export interface ProfileData extends User {
  headline: string;
  location_text: string;
  phone: string;
  address: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  skills: string[];
  education: EducationRow[];
  experience: ExperienceRow[];
  date_of_birth: string | null;
  has_photo: boolean;
  employee: EmployeeRecord | null;
  locked: Record<'email' | 'full_name' | 'role' | 'date_of_birth' | 'employee_code' | 'joined_on', boolean>;
  notification_prefs: Record<string, boolean>;
  notification_categories: { key: string; label: string }[];
  /** D-175: interview invitations and offers always go, whatever the switches say. */
  notification_note?: string;
  /** D-178: quiet hours and the Morning summary (also used by the website bell and the browser extension). */
  quiet_hours?: QuietHours;
  resume_versions: { id: string; filename: string; uploaded_at: string; current: boolean }[];
}

/** D-165: who a person goes to: their reporting manager, else their HR contact, else any HR person. */
export interface ReportingLine {
  manager: { id: string; user_id: string; name: string } | null;
  hr_contact: { id: string; name: string } | null;
  via: 'manager' | 'hr_contact' | 'hr';
  label: string;
}

export interface AdminUser extends User {
  created_at: string;
  employee: EmployeeRecord | null;
  date_of_birth?: string | null;
  status?: 'active' | 'invite_pending' | 'deactivated';
  status_label?: string;
  reporting?: ReportingLine | null;
  can_have_manager?: boolean;
}

export interface CompanyBrief {
  id: string;
  name: string;
  slug: string;
  industry: string;
  headquarters: string;
  logo_initials: string;
  logo_color: string;
}

export interface Company extends CompanyBrief {
  tagline: string;
  about: string;
  size: string;
  founded: number | null;
  offices: string[];
  culture: string;
  benefits: string[];
  hiring_process: { step: string; detail: string }[];
  website: string;
}

export interface CtcRange {
  min_lpa: number | null;
  max_lpa: number | null;
  label: string;
}

export type QuestionKind = 'yes_no' | 'number' | 'text';

export interface ScreeningQuestion {
  id: string;
  text: string;
  kind: QuestionKind;
  required: boolean;
  /** D-146: a deterministic rule, shown to the recruiter only; nothing is rejected automatically. */
  knockout?: { expect?: 'yes' | 'no'; min?: number; max?: number };
}

export interface CandidateDetails {
  compensation: {
    current_ctc_lpa: string | null;
    expected_ctc_lpa: string | null;
    notice_period: string | null;
    earliest_joining: string | null;
  };
  experience: { status: string | null; total_years: string | null; roles?: ExperienceRow[] };
  willing_to_relocate: boolean | null;
  answers: { question: string; answer: string }[];
  knockout?: { question: string; met: boolean }[];
  declared_at: string;
  terms_version: string;
  blind: boolean;
  personal?: { phone: string | null; current_city: string | null; date_of_birth: string | null };
  education?: Record<string, string | number | null>;
  links?: Record<string, string>;
  cover_letter?: string;
}

export interface Summary {
  role: Role;
  applications_total?: number;
  applications_by_status?: Record<string, number>;
  jobs_by_status?: Record<string, number>;
  users_by_role?: Record<string, number>;
  inactive_users?: number;
  emails_by_status?: Record<string, number>;
  open_jobs?: number;
}

// ---------------------------------------------------------------- week 3A
export type InterviewMode = 'video' | 'in_person' | 'phone';
export type InterviewStatus = 'pending' | 'scheduled' | 'completed' | 'no_show' | 'cancelled';

export interface Person {
  id: string;
  name: string;
  role?: string;
}

export interface InterviewRound {
  id: string;
  order: number;
  name: string;
  duration_minutes: number;
  mode: InterviewMode;
  mode_label: string;
  /** Prompt 2: the recruiter's technical interview or HR's HR round. */
  stage?: 'technical' | 'hr';
  stage_label?: string;
  interviewers_needed: number;
  pool?: Person[];
}

export interface Slot {
  id: string;
  starts_at: string;
  ends_at: string;
  label: string;
  status: 'open' | 'held' | 'taken' | 'withdrawn';
  held_until: string | null;
}

export interface Interview {
  id: string;
  application: string;
  job: { id: string; title: string };
  round: InterviewRound;
  status: InterviewStatus;
  status_label: string;
  starts_at: string | null;
  ends_at: string | null;
  when: string;
  mode: InterviewMode;
  mode_label: string;
  meeting_link: string;
  location: string;
  meeting_note: string;
  simulated: boolean;
  reschedule_count: number;
  interviewers: { id: string; name: string; status: 'assigned' | 'declined' }[];
  slots: Slot[];
  // Candidate view
  reschedules_left?: number;
  can_reschedule?: boolean;
  // Staff view
  candidate?: { code: string; full_name: string | null };
  attention?: string;
  attention_label?: string;
  scheduled_by?: string;
  scorecard_due_at?: string | null;
  my_assignment?: 'assigned' | 'declined' | null;
  my_scorecard_submitted?: boolean;
  can_decline?: boolean;
  can_mark_no_show?: boolean;
  can_submit_scorecard?: boolean;
}

export interface Criterion {
  key: string;
  label: string;
  kind: 'skill' | 'general';
}

export type Recommendation = 'strong_no' | 'no' | 'yes' | 'strong_yes';

export interface ScorecardItem {
  id: string;
  interviewer: { id: string; name: string };
  criteria: (Criterion & { rating: number | null; comment: string })[];
  recommendation: Recommendation;
  recommendation_label: string;
  summary: string;
  submitted_at: string;
}

export interface ScorecardSummary {
  submitted: number;
  expected: number;
  hidden: boolean;
  criteria: { key: string; label: string; average: number; count: number }[];
  recommendations: Record<Recommendation, number>;
}

export interface ScorecardPage {
  interview: Interview;
  template: Criterion[];
  comment_required_for: number[];
  mine: ScorecardItem | null;
  others: ScorecardItem[];
  others_hidden: boolean;
  summary: ScorecardSummary;
}

export interface OfferBrief {
  id: string;
  status: string;
  status_label: string;
  approval_step: '' | 'manager' | 'hr';
  approval_step_label: string;
  expires_on: string;
  created_at: string;
}

export interface ApplicationInterviews {
  application: string;
  status: string;
  hira_enabled: boolean;
  rounds: {
    round: InterviewRound;
    interview: Interview | null;
    outcome: 'passed' | 'not_passed' | null;
    summary: ScorecardSummary | null;
  }[];
  final_round_passed: boolean;
  technical_passed?: boolean;
  hr_round_passed?: boolean;
  stage?: 'technical' | 'hr' | null;
  can_schedule: boolean;
  offer: OfferBrief | null;
}

export interface InterviewPlan {
  job: { id: string; title: string };
  hira_enabled: boolean;
  rounds: InterviewRound[];
}

export type WorkingHours = Record<string, [string, string]>;

export interface Interviewer extends Person {
  skills: SkillRef[];
  working_hours: WorkingHours;
  active: boolean;
  interviews_this_week: number;
}

export interface Availability {
  timezone: string;
  working_hours: WorkingHours;
  skills: string[];
  blocked: { id: string; starts_at: string; ends_at: string; label: string; reason: string }[];
}

export interface AssignedInterviews {
  upcoming: Interview[];
  needs_feedback: Interview[];
  past: Interview[];
}

export interface OfferTerms {
  designation: string;
  department: string;
  location: string;
  reporting_manager_id?: string;
  reporting_manager_name: string;
  joining_date: string;
  fixed_pay: number;
  variable_pay: number;
  joining_bonus: number;
  total: number;
  display: { fixed_pay: string; variable_pay: string; joining_bonus: string; total: string };
  currency: 'INR';
}

export interface StaffOffer extends OfferBrief {
  application: string;
  job: { id: string; title: string };
  candidate: { code: string; full_name: string | null };
  terms: OfferTerms;
  created_by: string;
  approvals: Record<'manager' | 'hr', { name: string | null; at: string | null }>;
  rejected: { reason: string; at: string } | null;
  sent_at: string | null;
  responded_at: string | null;
  decline_reason: string;
  revoke_reason: string;
  has_letter: boolean;
  actions: Record<'edit' | 'submit' | 'approve' | 'reject' | 'send' | 'revoke', boolean> & { onboarding?: boolean };
  /** Set once onboarding is complete (the week 3B hire service ran). */
  hired?: { employee: string; code: string; joined_on: string } | null;
  /** HR's page for this candidate (documents and Complete onboarding). */
  pipeline_link?: string | null;
  /** Prompt 10: the only free text in the letter (HR writes or asks HIRA for a draft; pay stays in the terms). */
  letter_text?: { welcome_paragraph: string; role_summary: string };
}

export interface CandidateOffer extends OfferBrief {
  job: { title: string };
  terms: OfferTerms;
  sent_at: string | null;
  responded_at: string | null;
  can_respond: boolean;
  has_letter: boolean;
  acknowledgement: string;
  demo: boolean;
}

export interface HiraItem {
  id: string;
  action: string;
  label: string;
  reason_code: string;
  job: { id: string; title: string } | null;
  application: string | null;
  candidate: string;
  interview: string | null;
  round: string;
  created_at: string;
  link: string;
  needs_you?: boolean;
}

export interface HiraReportItem {
  key: string;
  label: string;
  count: number;
  link: string;
}

export interface HiraBriefing {
  since: string;
  counts: Record<string, number>;
  needs_you_count: number;
  needs_you: HiraItem[];
  /** Prompt 3: the role report (recruiter, HR, manager); counts only. */
  report?: { role: string; title: string; items: HiraReportItem[]; text: string } | null;
  activity?: string;
  message: string;
  spoken: string;
}

export interface HiraDay {
  date: string;
  scheduled: number;
  rescheduled: number;
  chased: number;
  reminders: number;
  needs_you: number;
}

export interface HiraSummary {
  days: number;
  kpis: Record<'actions' | 'scheduled' | 'reschedules' | 'replacements' | 'chased' | 'reminders' | 'needs_you', number>;
  by_day: HiraDay[];
  needs_you: HiraItem[];
  actions: { value: string; label: string }[];
}

export interface ScheduleLink {
  job: { title: string };
  round: InterviewRound;
  status: InterviewStatus;
  slots: Slot[];
  expires_at: string;
  hold_minutes: number;
  simulated: boolean;
}

// ------------------------------------------------------------------ Prompt 2: assignment round
export type QuestionKind2 = 'mcq' | 'msq' | 'short' | 'code';

export interface AssignmentQuestion {
  id: string;
  kind: QuestionKind2;
  section: string;
  prompt: string;
  marks: number;
  options?: string[];
  answer?: number[];
  keywords?: string[];
  language?: string;
}

export interface AssignmentTemplate {
  id: string;
  slug: string;
  name: string;
  kind: string;
  kind_label: string;
  description: string;
  instructions: string;
  duration_minutes: number;
  question_count: number;
  total_marks: number;
  sections: string[];
  questions: AssignmentQuestion[];
}

export interface AssignmentResultRow {
  application: string;
  candidate: string;
  stage: string;
  attempt_status: string;
  attempt_status_label: string;
  percent: number | null;
  passed: boolean;
  pending_review: number;
  tab_switches: number;
  paste_events: number;
  submitted_at: string | null;
  can_move: boolean;
}

export interface JobAssignmentData {
  job: { id: string; title: string };
  config: { template: AssignmentTemplate; duration_minutes: number; pass_percent: number; updated_at: string } | null;
  can_edit: boolean;
  results: AssignmentResultRow[];
}

export interface AnalysisQuestion extends AssignmentQuestion {
  answer_given: number | number[] | string | null;
  auto_marks: number;
  final_marks: number;
  reviewed: boolean;
  needs_review: boolean;
  keywords_found: string[];
  keywords_missing: string[];
  seconds: number;
  pastes: number;
}

export interface AssignmentAnalysis {
  application: string;
  job: { id: string; title: string };
  candidate: string;
  blind: boolean;
  status: string;
  attempt: {
    status: string;
    status_label: string;
    template: string;
    window_label: string;
    started_at: string | null;
    submitted_at: string | null;
    auto_submitted: boolean;
    duration_minutes: number;
    time_taken_seconds: number | null;
  };
  score: number | null;
  max_score: number;
  percent: number | null;
  pass_percent: number;
  passed: boolean;
  pending_review: number;
  sections: { section: string; score: number; max: number; percent: number }[];
  questions: AnalysisQuestion[];
  signals: { tab_switches: number; paste_events: number; time_taken_seconds: number | null; note: string };
  comparison: { submitted: number; rank: number | null; percentile: number | null };
  fit: Fit | null;
  can_review: boolean;
  can_move: boolean;
}

export interface TakeQuestion {
  id: string;
  kind: QuestionKind2;
  section: string;
  prompt: string;
  marks: number;
  options?: string[];
  language?: string;
}

export interface TakeAssignment {
  state: 'before' | 'open' | 'in_progress' | 'submitted' | 'missed' | 'closed';
  job: { title: string; company: string };
  template_name: string;
  instructions: string;
  window_start: string;
  window_end: string;
  window_label: string;
  duration_minutes: number;
  question_count: number;
  total_marks: number;
  server_now: string;
  started_elsewhere: boolean;
  deadline_at?: string;
  questions?: TakeQuestion[];
  answers?: Record<string, number | number[] | string | null>;
  time_spent?: Record<string, number>;
  submitted_at?: string;
  auto_submitted?: boolean;
  key?: string;
}

// ------------------------------------------------------------------ Prompt 2: HR pipeline and documents
export interface OnboardingDoc {
  id: string;
  kind: string;
  label: string;
  instructions: string;
  status: 'pending' | 'submitted' | 'approved' | 'reupload' | 'excused';
  status_label: string;
  filename: string;
  has_file: boolean;
  uploads: number;
  uploaded_at: string | null;
  reason: string;
  due_on: string | null;
  is_form: boolean;
  needs_id_number: boolean;
  id_type: string;
  id_type_label: string;
  id_number_masked: string;
  can_upload: boolean;
  bank?: { holder: string; bank: string; ifsc: string; account_masked: string };
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  /** Prompt 10: the name the candidate typed for this document, and the expiry HR recorded. */
  name_on_document?: string;
  expires_on?: string | null;
}

export interface DocSummary {
  total: number;
  counts: Record<string, number>;
  resolved: number;
  ready: boolean;
}

export interface MyDocuments {
  results: { application: string; job: string; company: string; documents: OnboardingDoc[]; summary: DocSummary }[];
  id_types: { value: string; label: string }[];
  formats: string;
}

export interface HrQueueRow {
  id: string;
  candidate: string;
  job: { id: string; title: string };
  company: string;
  stage: string;
  stage_label: string;
  since: string;
  hr_round: { status: string; starts_at: string | null } | null;
  hr_outcome: string;
  offer: OfferBrief | null;
  documents: DocSummary | null;
}

export interface HrQueue {
  stage: string;
  counts: Record<string, number>;
  labels: Record<string, string>;
  results: HrQueueRow[];
}

export interface HrCandidate {
  application: StaffApplication;
  company: string;
  rounds: {
    round: { id: string; name: string; stage: string; stage_label: string; duration_minutes: number };
    interview: Interview | null;
    outcome: string | null;
  }[];
  assignment: { percent: number; passed: boolean } | null;
  hr_outcome: { outcome: string; note: string; by: string | null; at: string | null };
  offer: OfferBrief | null;
  documents: OnboardingDoc[];
  documents_summary: DocSummary;
  default_manager: { id: string; name: string } | null;
  managers: { id: string; name: string; role: string }[];
  actions: StageAction[];
  can_record_outcome: boolean;
  can_create_offer: boolean;
  can_complete: boolean;
}

// ---------------------------------------------------------------- UI Part 2 (D-156)
/** GET /api/public/stats: live counts for the home ticker and the department strips. */
export interface PublicStats {
  open_roles: number;
  companies_hiring: number;
  new_this_week: number;
  /** Median days from application to Employee over hires in the last 365 days; null before any hire. */
  median_days_to_hire: number | null;
  hires_counted: number;
  departments: { slug: string; name: string; open_roles: number }[];
}

/** D-178: the person's quiet hours, Morning summary time and desktop notification types. */
export interface QuietHours {
  quiet_enabled: boolean;
  quiet_start: string;
  quiet_end: string;
  digest_time: string;
  time_zone: string;
  desktop_types: Record<string, boolean>;
  type_labels: Record<string, string>;
  essential_note?: string;
}
