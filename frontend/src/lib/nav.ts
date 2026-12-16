import { canVisit, type Role } from './policy';

export type IconName =
  | 'home'
  | 'briefcase'
  | 'search'
  | 'bell'
  | 'users'
  | 'building'
  | 'shield'
  | 'mail'
  | 'layers'
  | 'scale'
  | 'calendar'
  | 'sparkle'
  | 'document'
  | 'sun'
  | 'clock'
  | 'check'
  | 'clipboard'
  | 'compass'
  | 'chart'
  | 'user';

export interface NavItem {
  to: string;
  label: string;
  /** Route key in shared/policy.json that decides visibility. */
  route: string;
  icon: IconName;
  /** Optional narrowing for routes everyone may visit (e.g. the public job list). */
  only?: Role[];
}

export const NAV: NavItem[] = [
  { to: '/candidate', label: 'Dashboard', route: '/candidate', icon: 'home' },
  { to: '/candidate/onboarding', label: 'Onboarding', route: '/candidate/onboarding', icon: 'clipboard' },
  { to: '/jobs', label: 'Browse jobs', route: '/jobs', icon: 'search', only: ['candidate'] },
  { to: '/recruiter', label: 'Dashboard', route: '/recruiter', icon: 'home' },
  { to: '/recruiter/jobs', label: 'My jobs', route: '/recruiter/jobs', icon: 'briefcase' },
  { to: '/manager', label: 'Dashboard', route: '/manager', icon: 'home' },
  { to: '/employee', label: 'Dashboard', route: '/employee', icon: 'home' },
  { to: '/hr', label: 'Dashboard', route: '/hr', icon: 'home' },
  { to: '/admin', label: 'Dashboard', route: '/admin', icon: 'home' },
  { to: '/hr/jobs', label: 'All jobs', route: '/hr/jobs', icon: 'briefcase' },
  { to: '/hr/pipeline', label: 'Hiring pipeline', route: '/hr/pipeline', icon: 'layers' },
  // D-178: recruiters and HR (right after My jobs for recruiters, after Hiring pipeline for HR)
  { to: '/recruiter/leads', label: 'Sourcing leads', route: '/recruiter/leads', icon: 'compass' },
  { to: '/career', label: 'Career map', route: '/career', icon: 'compass' },
  { to: '/practice', label: 'Practice interview', route: '/practice', icon: 'sparkle' },
  { to: '/offers', label: 'Offers', route: '/offers', icon: 'document' },
  { to: '/hira', label: 'HIRA activity', route: '/hira', icon: 'sparkle' },
  { to: '/analytics', label: 'Analytics', route: '/analytics', icon: 'chart' },
  { to: '/interviews', label: 'My interviews', route: '/interviews', icon: 'calendar' },
  { to: '/internal-jobs', label: 'Internal jobs', route: '/internal-jobs', icon: 'briefcase' },
  { to: '/leave', label: 'Leave', route: '/leave', icon: 'sun' },
  { to: '/leave/approvals', label: 'Approvals', route: '/leave/approvals', icon: 'check' },
  { to: '/team-calendar', label: 'Team calendar', route: '/team-calendar', icon: 'calendar' },
  { to: '/attendance', label: 'Attendance', route: '/attendance', icon: 'clock' },
  { to: '/worktime', label: 'Work time', route: '/worktime', icon: 'clock' },
  { to: '/payroll', label: 'Payroll', route: '/payroll', icon: 'document' },
  { to: '/performance', label: 'Performance', route: '/performance', icon: 'check' },
  { to: '/team/insights', label: 'Team insights', route: '/team/insights', icon: 'chart' },
  { to: '/onboarding', label: 'Onboarding', route: '/onboarding', icon: 'clipboard' },
  { to: '/hr/policies', label: 'Policies and holidays', route: '/hr/policies', icon: 'document' },
  { to: '/hr/compliance', label: 'Compliance', route: '/hr/compliance', icon: 'shield' },
  { to: '/hr/tickets', label: 'Questions for HR', route: '/hr/tickets', icon: 'mail' },
  { to: '/admin/staff', label: 'People', route: '/admin/staff', icon: 'users' },
  { to: '/admin/org', label: 'Organisation', route: '/admin/org', icon: 'building' },
  { to: '/admin/audit', label: 'Audit log', route: '/admin/audit', icon: 'shield' },
  { to: '/admin/outbox', label: 'Email log', route: '/admin/outbox', icon: 'mail' },
  { to: '/admin/ai', label: 'HIRA AI', route: '/admin/ai', icon: 'sparkle' },
  { to: '/admin/reports', label: 'Admin reports', route: '/admin/reports', icon: 'chart' },
  { to: '/hr/fairness', label: 'Fairness check', route: '/hr/fairness', icon: 'scale' },
  { to: '/hr/settings', label: 'HR settings', route: '/hr/settings', icon: 'building' },
  { to: '/messages', label: 'Messages', route: '/messages', icon: 'mail' },
  { to: '/notifications', label: 'Notifications', route: '/notifications', icon: 'bell' },
  { to: '/profile', label: 'Profile', route: '/profile', icon: 'user' },
];

export function navFor(role: Role): NavItem[] {
  return NAV.filter((item) => canVisit(item.route, role) && (!item.only || item.only.includes(role)));
}
