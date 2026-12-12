import { HrDashboard, ManagerDashboard, RecruiterDashboard } from '@/pages/dashboards/StaffDashboards';

/** The recruiter, manager and HR homes (D-164): each role's own dashboard. */
export function StaffOverview({ role }: { role: 'recruiter' | 'manager' | 'hr' }) {
  if (role === 'recruiter') return <RecruiterDashboard />;
  if (role === 'hr') return <HrDashboard />;
  return <ManagerDashboard />;
}
