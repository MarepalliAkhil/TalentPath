import { Navigate } from 'react-router-dom';
import { PageLoader } from '@/components/ui';
import { useAuth } from './AuthContext';

/**
 * /dashboard (D-164): one address for "my home" that always opens the dashboard of the role the person has
 * now. The role comes from the server on every visit, so a candidate who becomes an employee gets the
 * employee dashboard here without anything to update.
 */
export function DashboardRedirect() {
  const { user, loading } = useAuth();
  if (loading) return <PageLoader />;
  if (!user) return <Navigate to="/login?next=%2Fdashboard" replace />;
  return <Navigate to={user.dashboard} replace />;
}
