"""Permission matrix driven by shared/policy.json.

For every endpoint and every principal (6 roles + anonymous) the request must be
allowed exactly when the policy says so: denied anonymous calls answer 401,
denied signed-in calls answer 403, and cron endpoints refuse anyone without the
secret header.
"""

from collections import namedtuple

import pytest
from django.urls import get_resolver

from core.permissions import resolve_action
from core.policy import INTERNAL, allowed_principals, load_policy
from core.views import PolicyAPIView
from notifications.models import Notification
from org.models import Company

from .conftest import PRINCIPALS

E = namedtuple("E", "action method path")

ORG = [
    ("departments", "department"),
    ("locations", "location"),
    ("job-levels", "level"),
    ("skills", "skill"),
    ("companies", "company"),
]

ENDPOINTS = [
    E("system.ping", "get", "/api/ping"),
    E("system.tick", "post", "/api/internal/tick"),
    E("system.nightly", "post", "/api/internal/nightly"),
    E("seo.sitemap", "get", "/sitemap.xml"),
    E("seo.robots", "get", "/robots.txt"),
    E("auth.csrf", "get", "/api/auth/csrf"),
    E("auth.register", "post", "/api/auth/register"),
    E("auth.login", "post", "/api/auth/login"),
    E("auth.logout", "post", "/api/auth/logout"),
    E("auth.refresh", "post", "/api/auth/refresh"),
    E("auth.me", "get", "/api/auth/me"),
    E("auth.password_reset", "post", "/api/auth/password-reset"),
    E("auth.password_reset_check", "get", "/api/auth/password-reset/check"),
    E("auth.password_reset_confirm", "post", "/api/auth/password-reset/confirm"),
    E("dashboard.home", "get", "/api/dashboard/home"),
    E("profile.read", "get", "/api/profile"),
    E("profile.update", "patch", "/api/profile"),
    E("profile.password", "post", "/api/profile/password"),
    E("profile.photo", "get", "/api/profile/photo"),
    E("profile.photo", "post", "/api/profile/photo"),
    E("profile.photo", "delete", "/api/profile/photo"),
    E("profile.notifications", "put", "/api/profile/notifications"),
    E("users.list", "get", "/api/users"),
    E("users.create", "post", "/api/users"),
    E("users.read", "get", "/api/users/{user}"),
    E("users.update", "patch", "/api/users/{user}"),
    E("users.hiring_managers", "get", "/api/hiring-managers"),
    E("people.picker", "get", "/api/people/picker?role=manager"),
    E("people.assign_manager", "post", "/api/people/reporting-manager"),
    E("people.settings", "get", "/api/people/settings"),
    E("people.resend_invite", "post", "/api/people/00000000-0000-0000-0000-000000000000/resend-invite"),
    E("jobs.board", "get", "/api/jobs/{job}/board"),
    E("applications.bulk_status", "post", "/api/jobs/{job}/applications/bulk-status"),
    E("applications.notes", "get", "/api/applications/{app}/notes"),
    E("applications.notes", "post", "/api/applications/{app}/notes"),
    E("applications.reveal", "post", "/api/applications/{app}/reveal"),
    E("hira.ask", "post", "/api/hira/ask"),
    E("hira.message", "post", "/api/hira/message"),
    E("fairness.check", "get", "/api/fairness/check"),
    E("interviews.plan_read", "get", "/api/jobs/{job}/interview-plan"),
    E("interviews.plan_update", "put", "/api/jobs/{job}/interview-plan"),
    E("interviewers.list", "get", "/api/interviewers"),
    E("interviewers.update", "patch", "/api/interviewers/{user}"),
    E("availability.manage", "get", "/api/availability"),
    E("availability.manage", "put", "/api/availability"),
    E("availability.manage", "post", "/api/availability/blocks"),
    E("availability.manage", "delete", "/api/availability/blocks/{block}"),
    E("interviews.mine", "get", "/api/my/interviews"),
    E("interviews.assigned", "get", "/api/interviews/assigned"),
    E("interviews.for_application", "get", "/api/applications/{app}/interviews"),
    E("interviews.propose", "post", "/api/applications/{app}/interviews/propose"),
    E("interviews.schedule_manual", "post", "/api/applications/{app}/interviews/manual"),
    E("interviews.hold", "post", "/api/interviews/{interview}/hold"),
    E("interviews.confirm", "post", "/api/interviews/{interview}/confirm"),
    E("interviews.reschedule", "post", "/api/interviews/{interview}/reschedule"),
    E("interviews.decline", "post", "/api/interviews/{interview}/decline"),
    E("interviews.no_show", "post", "/api/interviews/{interview}/no-show"),
    E("interviews.calendar", "get", "/api/interviews/{interview}/calendar.ics"),
    E("schedule.link", "get", "/api/schedule/{token}"),
    E("schedule.link", "post", "/api/schedule/{token}/hold"),
    E("schedule.link", "post", "/api/schedule/{token}/confirm"),
    E("scorecards.read", "get", "/api/interviews/{interview}/scorecards"),
    E("scorecards.submit", "post", "/api/interviews/{interview}/scorecards"),
    E("hira.briefing", "get", "/api/hira/briefing"),
    E("hira.briefing", "post", "/api/hira/briefing"),
    E("hira.activity", "get", "/api/hira/activity"),
    E("hira.activity", "get", "/api/hira/activity/summary"),
    E("offers.list", "get", "/api/offers"),
    E("offers.create", "post", "/api/applications/{app}/offers"),
    E("offers.read", "get", "/api/offers/{offer}"),
    E("offers.update", "patch", "/api/offers/{offer}"),
    E("offers.submit", "post", "/api/offers/{offer}/submit"),
    E("offers.approve", "post", "/api/offers/{offer}/approve"),
    E("offers.reject", "post", "/api/offers/{offer}/reject"),
    E("offers.send", "post", "/api/offers/{offer}/send"),
    E("offers.revoke", "post", "/api/offers/{offer}/revoke"),
    E("offers.accept", "post", "/api/offers/{offer}/accept"),
    E("offers.decline", "post", "/api/offers/{offer}/decline"),
    E("offers.letter", "get", "/api/offers/{offer}/letter"),
    E("offers.mine", "get", "/api/my/offers"),
    # week 3B: hire to onboard, leave, team calendar, attendance, HR settings
    # Prompt 2: assignment round, HR pipeline, joining documents, Complete onboarding
    E("onboarding.complete", "post", "/api/applications/{app}/onboarding/complete"),
    E("hr.fast_track", "post", "/api/applications/{app}/fast-track/onboarding"),
    E("onboarding.documents", "get", "/api/onboarding/documents"),
    E("onboarding.documents", "post", "/api/onboarding/documents/{doc}"),
    E("onboarding.review", "post", "/api/onboarding/documents/{doc}/review"),
    E("onboarding.document_file", "get", "/api/onboarding/documents/{doc}/file"),
    E("hr.pipeline", "get", "/api/hr/pipeline"),
    E("hr.pipeline", "get", "/api/hr/pipeline/{app}"),
    E("contact.send", "post", "/api/contact"),
    E("tour.state", "get", "/api/tour"),
    E("tour.state", "post", "/api/tour"),
    E("worktime.read", "get", "/api/worktime"),
    E("worktime.read", "get", "/api/worktime.csv"),
    E("payroll.read", "get", "/api/payroll"),
    E("payroll.read", "get", "/api/payroll/history"),
    E("payroll.pay", "get", "/api/payroll/pay/{emp}"),
    E("payroll.pay", "put", "/api/payroll/pay/{emp}"),
    E("payroll.pay", "post", "/api/payroll/pay/{emp}/preview"),
    E("payroll.review", "patch", "/api/payroll/lines/{pline}"),
    E("payroll.review", "post", "/api/payroll/lines/{pline}/corrections"),
    E("payroll.review", "post", "/api/payroll/runs/{prun}/submit"),
    E("payroll.approve", "post", "/api/payroll/runs/{prun}/hr-decision"),
    E("payroll.finalise", "post", "/api/payroll/runs/{prun}/finalise"),
    E("payroll.queue", "get", "/api/payroll/review-queue"),
    E("payroll.approve", "post", "/api/payroll/anomalies/{flag}/decide"),
    E("payroll.config", "get", "/api/payroll/rules"),
    E("payroll.config", "put", "/api/payroll/rules"),
    # Prompt 11: performance, manager insights and the admin audit agent
    E("performance.read", "get", "/api/performance"),
    E("performance.cycles", "post", "/api/performance/cycles"),
    E("performance.goals", "post", "/api/performance/goals"),
    E("performance.goals", "post", "/api/performance/goals/suggest"),
    E("performance.goals", "patch", "/api/performance/goals/{goal}"),
    E("performance.read", "get", "/api/performance/reviews/{review}"),
    E("performance.review", "post", "/api/performance/reviews/{review}/self"),
    E("performance.review", "post", "/api/performance/reviews/{review}/manager"),
    E("performance.review", "patch", "/api/performance/reviews/{review}/manager"),
    E("performance.review", "post", "/api/performance/reviews/{review}/draft-comment"),
    E("performance.calibrate", "post", "/api/performance/reviews/{review}/hr-decision"),
    E("insights.team", "get", "/api/insights/reports"),
    E("insights.team", "post", "/api/insights/reports"),
    E("insights.team", "get", "/api/insights/workload"),
    E("insights.team", "get", "/api/insights/pending"),
    E("insights.mine", "get", "/api/me/workload"),
    E("admin.reports", "get", "/api/admin/reports"),
    E("admin.reports", "post", "/api/admin/reports"),
    E("admin.demo_status", "get", "/api/admin/demo-data"),
    E("admin.demo_reset", "post", "/api/admin/demo-data"),
    E("payroll.corrections", "post", "/api/payroll/corrections/{pcorr}/decide"),
    E("payroll.payslips", "get", "/api/payroll/payslips"),
    E("payroll.payslip", "get", "/api/payroll/payslips/{pline}"),
    E("payroll.payslip", "get", "/api/payroll/payslips/{pline}/pdf"),
    E("payroll.config", "get", "/api/payroll/policies"),
    E("payroll.config", "put", "/api/payroll/policies/{location}"),
    E("applications.hr_outcome", "post", "/api/applications/{app}/hr-outcome"),
    E("interviews.link", "post", "/api/interviews/{interview}/link"),
    E("assignments.templates", "get", "/api/assignment-templates"),
    E("assignments.config_read", "get", "/api/jobs/{job}/assignment"),
    E("assignments.config_update", "put", "/api/jobs/{job}/assignment"),
    E("assignments.send", "post", "/api/applications/{app}/assignment/send"),
    E("assignments.read", "get", "/api/applications/{app}/assignment"),
    E("assignments.review", "post", "/api/applications/{app}/assignment/review"),
    E("assignments.take", "get", "/api/assignment/{atoken}"),
    E("assignments.take", "post", "/api/assignment/{atoken}/start"),
    E("assignments.take", "post", "/api/assignment/{atoken}/answers"),
    E("assignments.take", "post", "/api/assignment/{atoken}/submit"),
    E("onboarding.mine", "get", "/api/onboarding/me"),
    E("onboarding.mine", "post", "/api/onboarding/me"),
    E("onboarding.list", "get", "/api/onboarding"),
    E("onboarding.list", "get", "/api/onboarding/{emp}"),
    E("onboarding.task", "post", "/api/onboarding/tasks/{task}/complete"),
    E("onboarding.task", "post", "/api/onboarding/tasks/{task}/reopen"),
    E("onboarding.task", "get", "/api/onboarding/tasks/{task}/document"),
    E("leave.read", "get", "/api/leave/balances"),
    E("leave.apply", "post", "/api/leave/preview"),
    E("leave.read", "get", "/api/leave/requests"),
    E("leave.apply", "post", "/api/leave/requests"),
    E("leave.read", "get", "/api/leave/requests/{leave}"),
    E("leave.read", "get", "/api/leave/requests/{leave}/document"),
    E("leave.apply", "post", "/api/leave/requests/{leave}/cancel"),
    E("leave.approve", "post", "/api/leave/requests/{leave}/approve"),
    E("leave.approve", "post", "/api/leave/requests/{leave}/reject"),
    E("leave.approve", "get", "/api/leave/approvals"),
    E("leave.adjust", "post", "/api/leave/adjust"),
    E("team.calendar", "get", "/api/team-calendar"),
    E("hr.read", "get", "/api/hr/policies"),
    E("hr.attention", "get", "/api/hr/attention"),
    E("hr.config", "get", "/api/hr/config"),
    E("hr.config", "post", "/api/hr/config/leave-types"),
    E("hr.config", "patch", "/api/hr/config/leave-types/{leave_type}"),
    E("hr.config", "post", "/api/hr/config/holidays"),
    E("hr.config", "delete", "/api/hr/config/holidays/{holiday}"),
    E("hr.config", "patch", "/api/hr/config/work-policy/{work_policy}"),
    E("attendance.read", "get", "/api/attendance/me"),
    E("attendance.check", "post", "/api/attendance/check-in"),
    E("attendance.check", "post", "/api/attendance/check-out"),
    E("attendance.regularise", "post", "/api/attendance/regularisations"),
    E("attendance.approve", "post", "/api/attendance/regularisations/{reg}/decide"),
    E("attendance.team", "get", "/api/attendance/team"),
    E("attendance.team_days", "get", "/api/attendance/team/days"),
    # week 4A: career map, internal mobility, analytics, demo mode
    E("career.profile", "get", "/api/career/profile"),
    E("career.profile", "post", "/api/career/profile"),
    E("career.profile", "delete", "/api/career/profile"),
    E("career.map", "get", "/api/career/map"),
    E("career.map", "get", "/api/career/map/{job}"),
    E("career.next_role", "get", "/api/career/next-role"),
    E("internal.jobs", "get", "/api/internal/jobs"),
    E("internal.apply", "post", "/api/internal/jobs/{job}/apply"),
    E("analytics.read", "get", "/api/analytics/hiring"),
    E("analytics.read", "get", "/api/analytics/hiring/funnel.csv"),
    E("demo.config", "get", "/api/demo/config"),
    E("auth.demo_login", "post", "/api/auth/demo-login"),
    *[
        endpoint
        for resource, key in ORG
        for endpoint in (
            E("org.read", "get", f"/api/{resource}"),
            E("org.manage", "post", f"/api/{resource}"),
            E("org.manage", "patch", f"/api/{resource}/{{{key}}}"),
            E("org.manage", "delete", f"/api/{resource}/{{{key}}}"),
        )
    ],
    E("careers.list", "get", "/api/public/jobs"),
    E("careers.stats", "get", "/api/public/stats"),
    E("careers.detail", "get", "/api/public/jobs/{slug}"),
    E("jobs.list", "get", "/api/jobs"),
    E("jobs.create", "post", "/api/jobs"),
    E("jobs.read", "get", "/api/jobs/{job}"),
    E("jobs.update", "patch", "/api/jobs/{job}"),
    E("jobs.delete", "delete", "/api/jobs/{job}"),
    E("jobs.status", "post", "/api/jobs/{job}/status"),
    E("jobs.applications", "get", "/api/jobs/{job}/applications"),
    E("applications.create", "post", "/api/applications"),
    E("applications.draft", "get", "/api/applications/drafts/{slug}"),
    E("applications.draft", "put", "/api/applications/drafts/{slug}"),
    E("applications.draft", "delete", "/api/applications/drafts/{slug}"),
    E("apply_chat.start", "post", "/api/apply-chat/start"),
    E("apply_chat.verify", "post", "/api/apply-chat/verify"),
    E("apply_chat.account", "post", "/api/apply-chat/account"),
    E("apply_chat.use", "get", "/api/apply-chat/jobs/{slug}"),
    E("apply_chat.use", "post", "/api/apply-chat/jobs/{slug}/message"),
    E("apply_chat.use", "post", "/api/apply-chat/jobs/{slug}/resume"),
    E("apply_chat.use", "post", "/api/apply-chat/jobs/{slug}/later"),
    E("apply_chat.submit", "post", "/api/apply-chat/jobs/{slug}/submit"),
    E("apply_chat.transcript", "get", "/api/apply-chat/jobs/{slug}/transcript"),
    E("apply_chat.transcript", "delete", "/api/apply-chat/jobs/{slug}/transcript"),
    E("applications.list_mine", "get", "/api/applications"),
    E("applications.read", "get", "/api/applications/{app}"),
    E("applications.withdraw", "post", "/api/applications/{app}/withdraw"),
    E("applications.status", "post", "/api/applications/{app}/status"),
    E("applications.resume", "get", "/api/applications/{app}/resume"),
    E("notifications.list", "get", "/api/notifications"),
    E("notifications.read", "post", "/api/notifications/{notif}/read"),
    E("notifications.read_all", "post", "/api/notifications/read-all"),
    E("realtime.ticket", "post", "/api/realtime/ticket"),
    E("dashboard.summary", "get", "/api/dashboard/summary"),
    E("audit.list", "get", "/api/audit"),
    E("outbox.list", "get", "/api/outbox"),
    # D-175: browser extension, message threads and email webhooks
    E("outbox.retry", "post", "/api/outbox/{notif}/retry"),
    E("ext.devices", "get", "/api/ext/devices"),
    E("ext.devices", "post", "/api/ext/devices/pair-code"),
    E("ext.devices", "post", "/api/ext/devices/{notif}/revoke"),
    E("ext.pair", "post", "/api/ext/pair"),
    E("ext.summary", "get", "/api/ext/summary"),
    E("ext.notifications", "post", "/api/ext/notifications/read"),
    E("ext.actions", "get", "/api/ext/actions"),
    E("ext.actions", "post", "/api/ext/actions/none/{app}"),
    E("leads.list", "get", "/api/ext/leads"),
    E("ext.leads", "post", "/api/ext/leads"),
    E("leads.update", "patch", "/api/ext/leads/{notif}"),
    E("leads.invite", "post", "/api/ext/leads/{notif}/invite"),
    E("ext.preferences", "get", "/api/ext/preferences"),
    E("ext.preferences", "put", "/api/ext/preferences"),
    E("ext.renew", "post", "/api/ext/renew"),
    E("email.activity", "get", "/api/email/activity"),
    E("notifications.list", "post", "/api/notifications/release"),
    E("notifications.test", "post", "/api/notifications/test"),
    E("notifications.test", "post", "/api/ext/test-notification"),
    E("ext.dashboard_card", "get", "/api/ext/card"),
    E("ext.dashboard_card", "put", "/api/ext/card"),
    E("messages.draft", "post", "/api/messages/rewrite?kind=candidate"),
    E("messages.read", "get", "/api/messages/translate"),
    E("messages.read", "post", "/api/messages/translate"),
    E("messages.read", "get", "/api/messages/attachments/{notif}"),
    E("ext.signout", "post", "/api/ext/signout"),
    E("messages.list", "get", "/api/messages/threads"),
    E("messages.read", "get", "/api/messages/threads/{notif}"),
    E("messages.send", "post", "/api/messages/threads/{notif}"),
    E("messages.recipients", "get", "/api/messages/recipients"),
    E("messages.draft", "get", "/api/messages/templates?kind=candidate"),
    E("email.inbound", "post", "/api/email/inbound"),
    E("email.events", "post", "/api/email/events"),
    E("demo.inbox", "get", "/api/demo/inbox"),
    # Prompt 8: AI foundation and the person lifecycle
    E("ai.status", "get", "/api/ai/status"),
    E("ai.chat", "post", "/api/ai/chat"),
    E("ai.consent", "get", "/api/ai/consent"),
    E("ai.consent", "post", "/api/ai/consent"),
    E("ai.consent", "delete", "/api/ai/consent"),
    E("ai.memory", "get", "/api/ai/memory"),
    E("ai.memory", "delete", "/api/ai/memory"),
    E("ai.proposals", "get", "/api/ai/proposals"),
    E("ai.proposals", "post", "/api/ai/proposals/{proposal}/confirm"),
    E("ai.proposals", "post", "/api/ai/proposals/{proposal}/cancel"),
    E("ai.settings", "get", "/api/ai/settings"),
    E("ai.settings", "put", "/api/ai/settings"),
    E("ai.usage", "get", "/api/ai/usage"),
    E("ai.coach", "get", "/api/ai/coach/jobs"),
    E("ai.coach", "post", "/api/ai/coach/resume-feedback"),
    E("ai.coach", "get", "/api/ai/coach/interview-prep"),
    E("ai.coach", "get", "/api/ai/coach/practice"),
    E("ai.coach", "post", "/api/ai/coach/practice"),
    E("ai.coach", "get", "/api/ai/coach/practice/{mock}"),
    E("ai.coach", "post", "/api/ai/coach/practice/{mock}/answer"),
    E("ai.copilot", "post", "/api/ai/copilot/job-description"),
    E("ai.copilot", "post", "/api/ai/copilot/bias-check"),
    E("ai.copilot", "get", "/api/ai/copilot/applications/{app}/summary"),
    E("ai.copilot", "post", "/api/ai/copilot/applications/{app}/message-draft"),
    E("ai.copilot", "post", "/api/ai/copilot/applications/{app}/message"),
    E("ai.copilot", "post", "/api/ai/copilot/rounds/{round}/kit-draft"),
    E("interviews.plan_read", "get", "/api/ai/copilot/rounds/{round}/kit"),
    E("interviews.plan_update", "put", "/api/ai/copilot/rounds/{round}/kit"),
    E("people.exit", "post", "/api/people/{user}/exit"),
    E("people.hiring_record", "get", "/api/people/{user}/hiring-record"),
    E("people.hiring_record_grant", "get", "/api/people/{user}/hiring-record/grants"),
    E("people.hiring_record_grant", "post", "/api/people/{user}/hiring-record/grants"),
    E("people.hiring_record_grant", "delete", "/api/people/{user}/hiring-record/grants/{grant}"),
    # Prompt 10: HIRA for HR, new joiners and employees
    E("offers.update", "post", "/api/offers/{offer}/letter-text"),
    E("offers.update", "post", "/api/offers/{offer}/letter-draft"),
    E("onboarding.review", "get", "/api/hr/pipeline/{app}/document-check"),
    E("hr.compliance", "get", "/api/hr/compliance"),
    E("hr.tickets", "get", "/api/hr/tickets"),
    E("hr.tickets", "post", "/api/hr/tickets"),
    E("hr.tickets_manage", "get", "/api/hr/tickets/all"),
    E("hr.tickets_manage", "post", "/api/hr/tickets/{ticket}/answer"),
]

POLICY_DENIAL_CODES = {"not_authenticated", "permission_denied"}


def denial_code(response):
    data = getattr(response, "data", None)
    if isinstance(data, dict) and "detail" in data:
        return getattr(data["detail"], "code", None)
    return None


@pytest.fixture
def world(users, org, skills, application, team):
    from datetime import timedelta

    from django.utils import timezone

    from interviews import tokens
    from interviews.coordinator import get_plan
    from interviews.models import BlockedTime, Interview
    from offers.models import Offer

    job = application.job
    interview = Interview.objects.create(application=application, round=get_plan(job).rounds.first())
    offer = Offer(
        application=application,
        expires_on=timezone.now().date() + timedelta(days=5),
        created_by=users["recruiter"],
    )
    offer.data = {"designation": "Engineer", "fixed_pay": 100, "variable_pay": 0}
    offer.save()
    soon = timezone.now() + timedelta(days=1)
    block = BlockedTime.objects.create(
        user=users["employee"], starts_at=soon, ends_at=soon + timedelta(hours=1)
    )
    from datetime import date, time

    from hr.models import Holiday, LeaveRequest, LeaveType, OnboardingTask, Regularisation, WorkPolicy

    me = team["me"]
    leave_type = LeaveType.objects.get(location=me.location, code="casual")
    leave = LeaveRequest.objects.create(
        employee=team["junior"], leave_type=leave_type, start=date(2030, 3, 4), end=date(2030, 3, 4), days=1
    )
    task = OnboardingTask.objects.create(
        employee=me,
        title="Upload ID",
        category="documents",
        owner_kind="employee",
        owner=me.user,
        kind="upload",
        due_on=date(2030, 1, 2),
    )
    reg = Regularisation.objects.create(
        employee=team["junior"],
        date=date(2026, 1, 5),
        check_in=time(9, 30),
        check_out=time(18, 30),
        reason="Forgot",
    )
    holiday = Holiday.objects.create(location=me.location, date=date(2030, 8, 15), name="Independence Day")
    from assessments import services as assessments
    from assessments.models import AssignmentAttempt, AssignmentTemplate
    from hr.models import OnboardingDocument

    template = AssignmentTemplate.objects.get(slug="coding-concepts")
    attempt = AssignmentAttempt.objects.create(
        application=application,
        template=template,
        template_name=template.name,
        questions=template.questions,
        duration_minutes=30,
        pass_percent=60,
        window_start=timezone.now() + timedelta(days=1),
        window_end=timezone.now() + timedelta(days=1, hours=8),
        max_score=23,
    )
    doc = OnboardingDocument.objects.create(application=application, kind="pan")
    from hr.models import Employee
    from payroll import services as payroll

    for emp in Employee.objects.filter(manager=team["boss"]):
        payroll.set_pay(emp, users["manager"], "44000")
    prun = payroll.runs_for(users["manager"], date(2026, 3, 1), date(2026, 4, 15))[0]
    prun = payroll.complete_run(prun, users["manager"], users["hr"], users["admin"], today=date(2026, 4, 15))
    pline = prun.lines.get(employee=me)
    pcorr = payroll.request_correction(pline, users["manager"], amount="100", reason="Missed allowance")
    from accounts.models import HiringRecordGrant
    from ai.tools import create_proposal

    proposal = create_proposal(
        users["employee"], "propose_leave", {"leave_type": "casual"}, "Apply casual leave?"
    )
    grant = HiringRecordGrant.objects.create(
        person=users["employee"],
        grantee=users["manager"],
        reason="Policy matrix test",
        granted_by=users["hr"],
        expires_at=timezone.now() + timedelta(days=1),
    )
    from ai.models import MockInterview

    mock = MockInterview.objects.create(
        user=users["candidate"],
        job=job,
        job_title=job.title,
        round_type="hr",
        questions=[{"text": "Q", "skill": "", "look_for": ["x"]}],
    )
    from hr.models import HRTicket

    ticket = HRTicket.objects.create(user=users["employee"], subject="Pets", question="Can I bring my dog?")
    from payroll.models import AnomalyFlag
    from performance import services as perf
    from performance.models import Goal

    cycle = perf.create_cycle(users["hr"], {"starts_on": "2026-01-01"})
    review = perf.review_for(team["me"], cycle)
    goal = Goal.objects.create(
        employee=team["me"],
        cycle=cycle,
        title="Ship",
        measure="Items",
        target="3",
        weight=100,
        due_on=cycle.ends_on,
    )
    flag = AnomalyFlag.objects.create(run=prun, code="pay_change", message="Test flag")
    return {
        "review": review.id,
        "goal": goal.id,
        "flag": flag.id,
        "ticket": ticket.id,
        "mock": mock.id,
        "round": interview.round_id,
        "proposal": proposal.id,
        "grant": grant.id,
        "prun": prun.id,
        "pline": pline.id,
        "pcorr": pcorr.id,
        "doc": doc.id,
        "atoken": assessments.issue_link(attempt),
        "emp": me.id,
        "task": task.id,
        "leave": leave.id,
        "reg": reg.id,
        "holiday": holiday.id,
        "leave_type": leave_type.id,
        "work_policy": WorkPolicy.objects.get(location=me.location).id,
        "interview": interview.id,
        "offer": offer.id,
        "block": block.id,
        "token": tokens.issue(interview),
        "user": users["employee"].id,
        "department": org["department"].id,
        "location": org["location"].id,
        "level": org["level"].id,
        "skill": skills["kubernetes"].id,
        "company": Company.objects.create(name="Testwell Fictional Pvt. Ltd.").id,
        "slug": job.slug,
        "job": job.id,
        "app": application.id,
        "notif": Notification.objects.filter(user=users["candidate"]).first().id,
    }


@pytest.mark.parametrize("principal", PRINCIPALS)
@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=lambda e: f"{e.method.upper()} {e.path}")
def test_policy_matrix(endpoint, principal, world, client_for):
    client = client_for(principal)
    url = endpoint.path.format(**world)
    response = getattr(client, endpoint.method)(url, {}, format="json")
    allowed = allowed_principals(endpoint.action)

    if INTERNAL in allowed:
        assert response.status_code == 403, "cron endpoints need the secret header"
        return
    if principal in allowed:
        assert response.status_code < 500
        assert denial_code(response) not in POLICY_DENIAL_CODES, (
            f"{principal} should be allowed {endpoint.action}, got {response.status_code}"
        )
    else:
        expected = 401 if principal == "anonymous" else 403
        assert response.status_code == expected, (
            f"{principal} must be denied {endpoint.action}, got {response.status_code}"
        )
        assert denial_code(response) in POLICY_DENIAL_CODES


def _routed_views():
    def walk(patterns):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                yield from walk(pattern.url_patterns)
            else:
                yield pattern

    for pattern in walk(get_resolver().url_patterns):
        cls = getattr(pattern.callback, "cls", None)
        yield pattern, cls, getattr(pattern.callback, "initkwargs", {})


def test_every_route_is_a_policy_view_with_known_actions():
    known = set(load_policy()["actions"])
    routed = set()
    for pattern, cls, initkwargs in _routed_views():
        assert cls is not None and issubclass(cls, PolicyAPIView), f"{pattern} bypasses the policy"
        view = cls(**initkwargs)
        for method in ("get", "post", "put", "patch", "delete"):
            if hasattr(view, method):
                action = resolve_action(view, method.upper())
                assert action in known, f"{pattern} {method} maps to unknown action {action!r}"
                routed.add(action)
    assert routed == known, f"policy actions without a route: {known - routed}"


def test_matrix_covers_every_policy_action():
    assert {e.action for e in ENDPOINTS} == set(load_policy()["actions"])


def test_unknown_action_is_denied():
    assert allowed_principals("does.not.exist") == frozenset()
    assert allowed_principals(None) == frozenset()


@pytest.mark.parametrize(
    "action,expected",
    [
        ("jobs.create", {"recruiter", "hr"}),
        ("jobs.board", {"recruiter", "manager", "hr"}),
        ("applications.bulk_status", {"recruiter", "hr"}),
        ("applications.notes", {"recruiter", "manager", "hr"}),
        ("applications.reveal", {"hr"}),
        ("hira.message", {"candidate"}),
        ("ai.coach", {"candidate"}),
        ("ai.copilot", {"recruiter", "hr"}),
        ("fairness.check", {"hr"}),
        ("interviews.plan_update", {"recruiter", "hr"}),
        ("interviews.schedule_manual", {"recruiter", "hr"}),
        ("interviewers.update", {"hr"}),
        ("interviews.hold", {"candidate"}),
        ("interviews.confirm", {"candidate"}),
        ("interviews.reschedule", {"candidate"}),
        ("scorecards.submit", {"recruiter", "manager", "employee", "hr"}),
        ("hira.briefing", {"recruiter", "manager", "hr"}),
        ("payroll.corrections", {"admin"}),
        ("payroll.config", {"hr", "admin"}),
        ("payroll.payslips", {"recruiter", "manager", "employee", "hr"}),
        ("hira.activity", {"recruiter", "hr"}),
        ("offers.create", {"hr"}),
        ("offers.update", {"hr"}),
        ("offers.submit", {"hr"}),
        ("offers.revoke", {"hr"}),
        ("offers.approve", {"manager", "hr"}),
        ("offers.reject", {"manager", "hr"}),
        ("offers.send", {"hr"}),
        ("offers.decline", {"candidate", "employee"}),
        ("offers.mine", {"candidate", "employee"}),
        ("users.create", {"admin"}),
        ("users.update", {"admin"}),
        ("org.manage", {"admin"}),
        ("audit.list", {"admin"}),
        ("outbox.list", {"admin"}),
        ("applications.create", {"candidate"}),
        ("applications.draft", {"candidate"}),
        ("applications.read", {"candidate", "recruiter", "manager", "hr"}),
        ("applications.resume", {"candidate", "recruiter", "manager", "hr"}),
        ("users.read", {"admin"}),
        ("users.list", {"admin"}),
        ("applications.list_mine", {"candidate"}),
        ("applications.status", {"recruiter", "hr"}),
        ("auth.register", {"anonymous"}),
        ("apply_chat.start", {"anonymous"}),
        ("apply_chat.account", {"anonymous"}),
        ("apply_chat.submit", {"candidate"}),
        ("apply_chat.transcript", {"candidate"}),
        ("onboarding.complete", {"hr"}),
        ("hr.fast_track", {"hr"}),
        ("onboarding.review", {"hr"}),
        ("onboarding.documents", {"candidate"}),
        ("onboarding.document_file", {"candidate", "hr"}),
        ("hr.pipeline", {"hr"}),
        ("applications.hr_outcome", {"hr"}),
        ("interviews.link", {"recruiter", "hr"}),
        ("assignments.send", {"recruiter", "hr"}),
        ("assignments.review", {"recruiter", "hr"}),
        ("assignments.config_update", {"recruiter", "hr"}),
        ("assignments.read", {"recruiter", "manager", "hr"}),
        ("analytics.read", {"recruiter", "manager", "hr"}),
        ("internal.apply", {"employee"}),
        ("internal.jobs", {"employee"}),
        ("career.map", {"candidate", "employee"}),
        ("auth.demo_login", {"anonymous", "candidate", "recruiter", "manager", "employee", "hr", "admin"}),
        ("offers.accept", {"candidate", "employee"}),
        ("leave.adjust", {"hr"}),
        ("hr.config", {"hr"}),
        ("hr.attention", {"hr"}),
        ("hr.compliance", {"hr"}),
        ("payroll.approve", {"hr"}),
        ("payroll.finalise", {"admin"}),
        ("payroll.queue", {"hr", "admin"}),
        ("performance.calibrate", {"hr"}),
        ("performance.cycles", {"hr"}),
        ("admin.reports", {"admin"}),
        ("admin.demo_status", {"admin"}),
        ("admin.demo_reset", {"admin"}),
        ("hr.tickets_manage", {"hr"}),
        *[
            (action, {"recruiter", "manager", "employee", "hr"})
            for action in (
                "leave.apply",
                "leave.approve",
                "attendance.check",
                "attendance.approve",
                "team.calendar",
            )
        ],
    ],
)
def test_sensitive_actions_stay_narrow(action, expected):
    """Guards against someone loosening policy.json by accident."""
    assert allowed_principals(action) == frozenset(expected)


def test_policy_routes_and_dashboards_are_valid():
    policy = load_policy()
    assert policy["dashboards"] == {
        "candidate": "/candidate",
        "recruiter": "/recruiter",
        "manager": "/manager",
        "employee": "/employee",
        "hr": "/hr",
        "admin": "/admin",
    }
    for role, path in policy["dashboards"].items():
        assert role in policy["routes"][path]
