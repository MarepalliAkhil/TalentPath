import { Suspense, type ReactElement } from 'react';
import { Route, Routes } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { MotionRoot } from '@/components/motion';
import { useAppearanceSync } from '@/lib/appearance';
import { DashboardRedirect } from '@/auth/DashboardRedirect';
import { RequireRole } from '@/auth/RequireRole';
import { AppShell } from '@/components/AppShell';
import { BackgroundProvider } from '@/components/Backdrop';
import { PublicLayout } from '@/components/PublicLayout';
import { WakeNotice } from '@/components/WakeNotice';
import { PageLoader } from '@/components/ui';
import { lazyPage } from '@/lib/lazyPage';
import { HomePage } from '@/pages/public/HomePage';
import { LoginPage } from '@/pages/public/LoginPage';
import { NotFoundPage } from '@/pages/public/NotFoundPage';
import { useRouteScroll } from '@/lib/routeScroll';

// Pages load on demand (D-170): each page is its own file, fetched the first time it is opened.
const AdminOverview = lazyPage(() => import('@/pages/admin/AdminOverview').then((m) => m.AdminOverview));
const AiAdminPage = lazyPage(() => import('@/pages/admin/AiAdminPage').then((m) => m.AiAdminPage));
const AuditPage = lazyPage(() => import('@/pages/admin/AuditPage').then((m) => m.AuditPage));
const FairnessPage = lazyPage(() => import('@/pages/admin/FairnessPage').then((m) => m.FairnessPage));
const OrgAdminPage = lazyPage(() => import('@/pages/admin/OrgAdminPage').then((m) => m.OrgAdminPage));
const OutboxPage = lazyPage(() => import('@/pages/admin/OutboxPage').then((m) => m.OutboxPage));
const StaffAdminPage = lazyPage(() => import('@/pages/admin/StaffAdminPage').then((m) => m.StaffAdminPage));
const AssignmentAnalysisPage = lazyPage(() => import('@/pages/assignments/AssignmentAnalysisPage').then((m) => m.AssignmentAnalysisPage));
const AssignmentSetupPage = lazyPage(() => import('@/pages/assignments/AssignmentSetupPage').then((m) => m.AssignmentSetupPage));
const TakeAssignmentPage = lazyPage(() => import('@/pages/assignments/TakeAssignmentPage').then((m) => m.TakeAssignmentPage));
const ApplyPage = lazyPage(() => import('@/pages/candidate/ApplyPage').then((m) => m.ApplyPage));
const ApplyChatPage = lazyPage(() => import('@/pages/candidate/ApplyChatPage').then((m) => m.ApplyChatPage));
const CandidateDashboard = lazyPage(() => import('@/pages/candidate/CandidateDashboard').then((m) => m.CandidateDashboard));
const CandidateOfferPage = lazyPage(() => import('@/pages/candidate/CandidateOfferPage').then((m) => m.CandidateOfferPage));
const CandidateOnboardingPage = lazyPage(() => import('@/pages/candidate/CandidateOnboardingPage').then((m) => m.CandidateOnboardingPage));
const AnalyticsPage = lazyPage(() => import('@/pages/growth/AnalyticsPage').then((m) => m.AnalyticsPage));
const CareerJobPage = lazyPage(() => import('@/pages/growth/CareerJobPage').then((m) => m.CareerJobPage));
const PracticePage = lazyPage(() => import('@/pages/candidate/PracticePage').then((m) => m.PracticePage));
const CareerPage = lazyPage(() => import('@/pages/growth/CareerPage').then((m) => m.CareerPage));
const InternalJobsPage = lazyPage(() => import('@/pages/growth/InternalJobsPage').then((m) => m.InternalJobsPage));
const HiraActivityPage = lazyPage(() => import('@/pages/hira/HiraActivityPage').then((m) => m.HiraActivityPage));
const ApprovalsPage = lazyPage(() => import('@/pages/hr/ApprovalsPage').then((m) => m.ApprovalsPage));
const AttendancePage = lazyPage(() => import('@/pages/hr/AttendancePage').then((m) => m.AttendancePage));
const HrCandidatePage = lazyPage(() => import('@/pages/hr/HrCandidatePage').then((m) => m.HrCandidatePage));
const HrPipelinePage = lazyPage(() => import('@/pages/hr/HrPipelinePage').then((m) => m.HrPipelinePage));
const HrSettingsPage = lazyPage(() => import('@/pages/hr/HrSettingsPage').then((m) => m.HrSettingsPage));
const LeavePage = lazyPage(() => import('@/pages/hr/LeavePage').then((m) => m.LeavePage));
const OnboardingDetailPage = lazyPage(() => import('@/pages/hr/OnboardingDetailPage').then((m) => m.OnboardingDetailPage));
const OnboardingPage = lazyPage(() => import('@/pages/hr/OnboardingPage').then((m) => m.OnboardingPage));
const HrCompliancePage = lazyPage(() => import('@/pages/hr/HrCompliancePage').then((m) => m.HrCompliancePage));
const PerformancePage = lazyPage(() => import('@/pages/performance/PerformancePage').then((m) => m.PerformancePage));
const ReviewPage = lazyPage(() => import('@/pages/performance/ReviewPage').then((m) => m.ReviewPage));
const TeamInsightsPage = lazyPage(() => import('@/pages/team/TeamInsightsPage').then((m) => m.TeamInsightsPage));
const AdminReportsPage = lazyPage(() => import('@/pages/admin/AdminReportsPage').then((m) => m.AdminReportsPage));
const HrTicketsPage = lazyPage(() => import('@/pages/hr/HrTicketsPage').then((m) => m.HrTicketsPage));
const PoliciesPage = lazyPage(() => import('@/pages/hr/PoliciesPage').then((m) => m.PoliciesPage));
const TeamCalendarPage = lazyPage(() => import('@/pages/hr/TeamCalendarPage').then((m) => m.TeamCalendarPage));
const WelcomePage = lazyPage(() => import('@/pages/hr/WelcomePage').then((m) => m.WelcomePage));
const AvailabilityPage = lazyPage(() => import('@/pages/interviews/AvailabilityPage').then((m) => m.AvailabilityPage));
const MyInterviewsPage = lazyPage(() => import('@/pages/interviews/MyInterviewsPage').then((m) => m.MyInterviewsPage));
const ScorecardPage = lazyPage(() => import('@/pages/interviews/ScorecardPage').then((m) => m.ScorecardPage));
const OfferDetailPage = lazyPage(() => import('@/pages/offers/OfferDetailPage').then((m) => m.OfferDetailPage));
const OffersPage = lazyPage(() => import('@/pages/offers/OffersPage').then((m) => m.OffersPage));
const DemoInboxPage = lazyPage(() => import('@/pages/public/DemoInboxPage').then((m) => m.DemoInboxPage));
const ForRecruitersPage = lazyPage(() => import('@/pages/public/ForRecruitersPage').then((m) => m.ForRecruitersPage));
const ForgotPasswordPage = lazyPage(() => import('@/pages/public/ForgotPasswordPage').then((m) => m.ForgotPasswordPage));
const JobDetailPage = lazyPage(() => import('@/pages/public/JobDetailPage').then((m) => m.JobDetailPage));
const JobsPage = lazyPage(() => import('@/pages/public/JobsPage').then((m) => m.JobsPage));
const PayrollPage = lazyPage(() => import('@/pages/payroll/PayrollPage').then((m) => m.PayrollPage));
const PayslipPage = lazyPage(() => import('@/pages/payroll/PayslipPage').then((m) => m.PayslipPage));
const WorkTimePage = lazyPage(() => import('@/pages/payroll/WorkTimePage').then((m) => m.WorkTimePage));
const PrivacyPage = lazyPage(() => import('@/pages/public/LegalPages').then((m) => m.PrivacyPage));
const TermsPage = lazyPage(() => import('@/pages/public/LegalPages').then((m) => m.TermsPage));
const RegisterPage = lazyPage(() => import('@/pages/public/RegisterPage').then((m) => m.RegisterPage));
const ResetPasswordPage = lazyPage(() => import('@/pages/public/ResetPasswordPage').then((m) => m.ResetPasswordPage));
const ScheduleLinkPage = lazyPage(() => import('@/pages/public/ScheduleLinkPage').then((m) => m.ScheduleLinkPage));
const NotificationsPage = lazyPage(() => import('@/pages/shared/NotificationsPage').then((m) => m.NotificationsPage));
const ProfilePage = lazyPage(() => import('@/pages/shared/ProfilePage').then((m) => m.ProfilePage));
const MessagesPage = lazyPage(() => import('@/pages/messages/MessagesPage').then((m) => m.MessagesPage));
const LeadsPage = lazyPage(() => import('@/pages/staff/LeadsPage').then((m) => m.LeadsPage));
const EmployeeDashboard = lazyPage(() => import('@/pages/staff/EmployeeDashboard').then((m) => m.EmployeeDashboard));
const InterviewPlanPage = lazyPage(() => import('@/pages/staff/InterviewPlanPage').then((m) => m.InterviewPlanPage));
const JobApplicationsPage = lazyPage(() => import('@/pages/staff/JobApplicationsPage').then((m) => m.JobApplicationsPage));
const JobFormPage = lazyPage(() => import('@/pages/staff/JobFormPage').then((m) => m.JobFormPage));
const JobsManagePage = lazyPage(() => import('@/pages/staff/JobsManagePage').then((m) => m.JobsManagePage));
const PipelineBoardPage = lazyPage(() => import('@/pages/staff/PipelineBoardPage').then((m) => m.PipelineBoardPage));
const StaffOverview = lazyPage(() => import('@/pages/staff/StaffOverview').then((m) => m.StaffOverview));

/** Every protected element is wrapped in RequireRole with its key from shared/policy.json. */
const guard = (route: string, element: ReactElement) => <RequireRole route={route}>{element}</RequireRole>;

export function AppRoutes() {
  const { user } = useAuth();
  // Theme, "Reduce transparency" and "Reduce motion" for this person (Prompt 6, src/lib/appearance.ts).
  useAppearanceSync(user?.id);
  // New pages open at the top (or their #hash); Back returns to where you were (D-172).
  useRouteScroll();
  return (
    <MotionRoot>
      <WakeNotice />
      {/* One persistent background photo behind every page; it crossfades when the page's photo changes. */}
      <BackgroundProvider>
        <Suspense fallback={<PageLoader />}>
          <Routes>
            <Route element={<PublicLayout />}>
              <Route index element={<HomePage />} />
              <Route path="jobs" element={<JobsPage />} />
              <Route path="jobs/:slug" element={<JobDetailPage />} />
              <Route path="jobs/:slug/apply" element={guard('/jobs/:slug/apply', <ApplyPage />)} />
              {/* Apply with HIRA (D-144): open to everyone; the page signs new candidates up by email code. */}
              <Route path="jobs/:slug/apply-chat" element={<ApplyChatPage />} />
              <Route path="dashboard" element={<DashboardRedirect />} />
              <Route path="login" element={<LoginPage />} />
              <Route path="register" element={<RegisterPage />} />
              <Route path="forgot-password" element={<ForgotPasswordPage />} />
              <Route path="reset-password" element={<ResetPasswordPage />} />
              <Route path="demo-inbox" element={<DemoInboxPage />} />
              <Route path="schedule/:token" element={<ScheduleLinkPage />} />
              <Route path="assignment/:token" element={<TakeAssignmentPage />} />
              <Route path="for-recruiters" element={<ForRecruitersPage />} />
              <Route path="terms" element={<TermsPage />} />
              <Route path="privacy" element={<PrivacyPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
            <Route element={<AppShell />}>
              <Route path="candidate" element={guard('/candidate', <CandidateDashboard />)} />
              <Route path="candidate/offers/:id" element={guard('/candidate/offers/:id', <CandidateOfferPage />)} />
              <Route path="candidate/onboarding" element={guard('/candidate/onboarding', <CandidateOnboardingPage />)} />
              <Route path="recruiter" element={guard('/recruiter', <StaffOverview role="recruiter" />)} />
              <Route path="recruiter/jobs" element={guard('/recruiter/jobs', <JobsManagePage scope="mine" />)} />
              <Route path="recruiter/jobs/new" element={guard('/recruiter/jobs/new', <JobFormPage />)} />
              <Route path="recruiter/jobs/:id/edit" element={guard('/recruiter/jobs/:id/edit', <JobFormPage />)} />
              <Route path="recruiter/jobs/:id/applications" element={guard('/recruiter/jobs/:id/applications', <JobApplicationsPage />)} />
              <Route path="recruiter/jobs/:id/board" element={guard('/recruiter/jobs/:id/board', <PipelineBoardPage />)} />
              <Route
                path="recruiter/jobs/:id/interview-plan"
                element={guard('/recruiter/jobs/:id/interview-plan', <InterviewPlanPage />)}
              />
              <Route path="recruiter/jobs/:id/assignment" element={guard('/recruiter/jobs/:id/assignment', <AssignmentSetupPage />)} />
              <Route
                path="recruiter/applications/:id/assignment"
                element={guard('/recruiter/applications/:id/assignment', <AssignmentAnalysisPage />)}
              />
              <Route path="hira" element={guard('/hira', <HiraActivityPage />)} />
              <Route path="interviews" element={guard('/interviews', <MyInterviewsPage />)} />
              <Route path="interviews/availability" element={guard('/interviews/availability', <AvailabilityPage />)} />
              <Route path="interviews/:id/scorecard" element={guard('/interviews/:id/scorecard', <ScorecardPage />)} />
              <Route path="offers" element={guard('/offers', <OffersPage />)} />
              <Route path="offers/:id" element={guard('/offers/:id', <OfferDetailPage />)} />
              <Route path="career" element={guard('/career', <CareerPage />)} />
              <Route path="career/jobs/:id" element={guard('/career/jobs/:id', <CareerJobPage />)} />
              <Route path="practice" element={guard('/practice', <PracticePage />)} />
              <Route path="internal-jobs" element={guard('/internal-jobs', <InternalJobsPage />)} />
              <Route path="analytics" element={guard('/analytics', <AnalyticsPage />)} />
              <Route path="welcome" element={guard('/welcome', <WelcomePage />)} />
              <Route path="onboarding" element={guard('/onboarding', <OnboardingPage />)} />
              <Route path="onboarding/:id" element={guard('/onboarding/:id', <OnboardingDetailPage />)} />
              <Route path="leave" element={guard('/leave', <LeavePage />)} />
              <Route path="leave/approvals" element={guard('/leave/approvals', <ApprovalsPage />)} />
              <Route path="team-calendar" element={guard('/team-calendar', <TeamCalendarPage />)} />
              <Route path="attendance" element={guard('/attendance', <AttendancePage />)} />
              <Route path="worktime" element={guard('/worktime', <WorkTimePage />)} />
              <Route path="payroll" element={guard('/payroll', <PayrollPage />)} />
              <Route path="payroll/payslips/:id" element={guard('/payroll/payslips/:id', <PayslipPage />)} />
              <Route path="hr/policies" element={guard('/hr/policies', <PoliciesPage />)} />
              <Route path="hr/compliance" element={guard('/hr/compliance', <HrCompliancePage />)} />
              <Route path="hr/tickets" element={guard('/hr/tickets', <HrTicketsPage />)} />
              <Route path="performance" element={guard('/performance', <PerformancePage />)} />
              <Route path="performance/reviews/:id" element={guard('/performance/reviews/:id', <ReviewPage />)} />
              <Route path="team/insights" element={guard('/team/insights', <TeamInsightsPage />)} />
              <Route path="admin/reports" element={guard('/admin/reports', <AdminReportsPage />)} />
              <Route path="hr/settings" element={guard('/hr/settings', <HrSettingsPage />)} />
              <Route path="hr/pipeline" element={guard('/hr/pipeline', <HrPipelinePage />)} />
              <Route path="hr/pipeline/:id" element={guard('/hr/pipeline/:id', <HrCandidatePage />)} />
              <Route path="manager" element={guard('/manager', <StaffOverview role="manager" />)} />
              <Route path="employee" element={guard('/employee', <EmployeeDashboard />)} />
              <Route path="hr" element={guard('/hr', <StaffOverview role="hr" />)} />
              <Route path="admin" element={guard('/admin', <AdminOverview />)} />
              <Route path="hr/jobs" element={guard('/hr/jobs', <JobsManagePage scope="all" />)} />
              <Route path="admin/staff" element={guard('/admin/staff', <StaffAdminPage />)} />
              <Route path="admin/org" element={guard('/admin/org', <OrgAdminPage />)} />
              <Route path="admin/audit" element={guard('/admin/audit', <AuditPage />)} />
              <Route path="admin/outbox" element={guard('/admin/outbox', <OutboxPage />)} />
              <Route path="admin/ai" element={guard('/admin/ai', <AiAdminPage />)} />
              <Route path="hr/fairness" element={guard('/hr/fairness', <FairnessPage />)} />
              <Route path="profile" element={guard('/profile', <ProfilePage />)} />
              <Route path="notifications" element={guard('/notifications', <NotificationsPage />)} />
              <Route path="messages" element={guard('/messages', <MessagesPage />)} />
              <Route path="messages/:id" element={guard('/messages/:id', <MessagesPage />)} />
              <Route path="recruiter/leads" element={guard('/recruiter/leads', <LeadsPage />)} />
            </Route>
          </Routes>
        </Suspense>
      </BackgroundProvider>
    </MotionRoot>
  );
}
