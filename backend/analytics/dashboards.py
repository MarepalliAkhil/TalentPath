"""Role dashboards (D-164): one read-only summary per role for the home page after sign-in.

Every number and every list here comes from the same scoped querysets the full pages use
(visible_jobs, approvals_for, regularisations_for, leave_scope, team_of, ...), so a dashboard can
never show more than the person could already open. Nothing here writes anything. The "Needs you"
items carry only ids; the buttons on the dashboard call the existing endpoints (same checks, same
"Are you sure?" confirmation).

Shape (all roles):
    {role, today, kpis: [{key, label, value, previous, link}], needs: [{id, kind, title, detail, link,
     target, meta}], charts: [Section-like dicts], recent: [{id, at, title, link}], extra: {...}}

`previous` is the same count for the seven days before the current seven-day window (null for a
snapshot such as "open jobs", where a week-ago value is not kept).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from statistics import median

from django.db.models import Count, Sum
from django.utils import timezone

from accounts.models import Role, User
from interviews.timeutil import IST, ist, today_ist

NEEDS_LIMIT = 8
WEEK = timedelta(days=7)


# ---------------------------------------------------------------- small helpers
def _kpi(key, label, value, previous=None, link=""):
    return {"key": key, "label": label, "value": value, "previous": previous, "link": link}


def _need(kind, target, title, detail="", link="", **meta):
    return {
        "id": f"{kind}:{target}",
        "kind": kind,
        "target": str(target),
        "title": title,
        "detail": detail,
        "link": link,
        "meta": meta,
    }


def _section(key, title, summary, chart_type, x, series, rows, columns=None):
    cols = columns or [{"key": x, "label": x.replace("_", " ").capitalize()}] + [
        {"key": s["key"], "label": s["label"]} for s in series
    ]
    return {
        "key": key,
        "title": title,
        "summary": summary,
        "chart": {"type": chart_type, "x": x, "series": series} if rows else None,
        "columns": cols,
        "rows": rows,
        "note": "",
    }


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=IST)


def _windows(now):
    """(this week start, last week start) as aware datetimes: the last 7 days and the 7 before."""
    return now - WEEK, now - 2 * WEEK


def _flow(qs, field, now):
    """Count in the last seven days and in the seven days before (for the change versus last week)."""
    this_start, last_start = _windows(now)
    return (
        qs.filter(**{f"{field}__gte": this_start}).count(),
        qs.filter(**{f"{field}__gte": last_start, f"{field}__lt": this_start}).count(),
    )


def _months(today: date, n: int) -> list[date]:
    first = today.replace(day=1)
    out = []
    for _ in range(n):
        out.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    return list(reversed(out))


def _month_label(d: date) -> str:
    return d.strftime("%b %Y")


def _recent_notifications(user, limit=8):
    from notifications.models import Notification

    return [
        {"id": str(n.id), "at": n.created_at.isoformat(), "title": n.title, "link": n.link}
        for n in Notification.objects.filter(user=user).order_by("-created_at")[:limit]
    ]


def _label(application):
    from hira.activity import candidate_label

    return candidate_label(application)


# ---------------------------------------------------------------- recruiter
def recruiter(user, now) -> dict:
    from applications.models import Application, ApplicationEvent
    from applications.models import ApplicationStatus as S
    from assessments.models import AssignmentAttempt, AttemptStatus
    from interviews.models import Interview, InterviewAssignment, InterviewStatus, Scorecard
    from jobs.models import JobStatus
    from jobs.services import visible_jobs

    today = today_ist(now)
    jobs = visible_jobs(user, with_counts=False)
    apps = Application.objects.filter(job__in=jobs.values("pk")).select_related("job", "candidate")
    this_new, last_new = _flow(apps, "created_at", now)
    new_today = apps.filter(created_at__gte=_day_start(today)).count()
    new_today_last_week = apps.filter(
        created_at__gte=_day_start(today - WEEK), created_at__lt=_day_start(today - WEEK + timedelta(days=1))
    ).count()
    waiting = apps.filter(status=S.APPLIED)
    to_review = AssignmentAttempt.objects.filter(
        application__in=apps, status=AttemptStatus.SUBMITTED, reviewed_at__isnull=True
    ).select_related("application", "application__job", "application__candidate")
    interviews = Interview.objects.filter(application__in=apps).select_related(
        "application", "application__job", "application__candidate", "round"
    )
    day_start = _day_start(today)
    todays = interviews.filter(
        status=InterviewStatus.SCHEDULED,
        starts_at__gte=day_start,
        starts_at__lt=day_start + timedelta(days=1),
    ).order_by("starts_at")
    sent_hr = ApplicationEvent.objects.filter(application__in=apps, to_status=S.SELECTED)
    sent_this, sent_last = _flow(sent_hr, "created_at", now)

    kpis = [
        _kpi("open_jobs", "Open jobs", jobs.filter(status=JobStatus.OPEN).count(), link="/recruiter/jobs"),
        _kpi("new_today", "New applications today", new_today, new_today_last_week),
        _kpi("waiting_shortlist", "Waiting to shortlist", waiting.count(), link="/recruiter/jobs"),
        _kpi("assignments_review", "Assignments to review", to_review.count()),
        _kpi("interviews_today", "Interviews today", todays.count(), link="/interviews"),
        _kpi("sent_to_hr", "Sent to HR this week", sent_this, sent_last),
    ]

    needs = []
    for app in waiting.order_by("created_at")[:4]:
        needs.append(
            _need(
                "new_applicant",
                app.id,
                _label(app),
                f"Applied to {app.job.title}",
                f"/recruiter/jobs/{app.job_id}/board",
                job=app.job.title,
            )
        )
    for att in to_review.order_by("submitted_at")[:3]:
        a = att.application
        needs.append(
            _need(
                "assignment_review",
                a.id,
                _label(a),
                f"Assignment answers to mark for {a.job.title}",
                f"/recruiter/applications/{a.id}/assignment",
            )
        )
    active = (InterviewStatus.PENDING, InterviewStatus.SCHEDULED, InterviewStatus.COMPLETED)
    tech = apps.filter(status=S.TECHNICAL)
    for app in tech.exclude(interviews__status__in=active).distinct()[:3]:
        needs.append(
            _need(
                "schedule_interview",
                app.id,
                _label(app),
                f"Technical interview to schedule for {app.job.title}",
                f"/recruiter/jobs/{app.job_id}/board",
            )
        )
    done = tech.filter(interviews__status=InterviewStatus.COMPLETED).exclude(
        interviews__status__in=(InterviewStatus.PENDING, InterviewStatus.SCHEDULED)
    )
    for app in done.distinct()[:3]:
        needs.append(
            _need(
                "send_to_hr",
                app.id,
                _label(app),
                f"Interviews done for {app.job.title}: send to HR when selected",
                f"/recruiter/jobs/{app.job_id}/board",
            )
        )
    overdue = (
        InterviewAssignment.objects.filter(
            interviewer=user,
            status="assigned",
            interview__ends_at__lt=now,
            interview__status__in=(InterviewStatus.SCHEDULED, InterviewStatus.COMPLETED),
        )
        .exclude(interview__in=Scorecard.objects.filter(interviewer=user).values("interview"))
        .select_related("interview__application__job")
    )
    for asg in overdue[:3]:
        needs.append(
            _need(
                "scorecard_due",
                asg.interview_id,
                f"Scorecard for {asg.interview.application.job.title}",
                "Your interview has ended; your scorecard is still open",
                f"/interviews/{asg.interview_id}/scorecard",
            )
        )

    # Charts: funnel per job (top 5 by applications), source, time to hire (6 months).
    order = [S.APPLIED, S.SHORTLISTED, S.ASSIGNMENT, S.TECHNICAL, S.SELECTED, S.HR_ROUND, S.OFFER, S.HIRED]
    top = jobs.annotate(n=Count("applications")).filter(n__gt=0).order_by("-n")[:5]
    funnel_rows = []
    for job in top:
        counts = Counter(apps.filter(job=job).values_list("status", flat=True))
        row = {"job": job.title[:28]}
        for s in order:
            idx = order.index(s)
            row[s] = sum(counts.get(t, 0) for t in order[idx:])  # reached this stage or beyond
        funnel_rows.append(row)
    funnel = _section(
        "funnel",
        "Pipeline funnel per job",
        "How many candidates reached each stage in your busiest jobs.",
        "bar",
        "job",
        [
            {"key": s, "label": S(s).label.split(" (")[0]}
            for s in (S.APPLIED, S.SHORTLISTED, S.TECHNICAL, S.HIRED)
        ],
        funnel_rows,
        columns=[{"key": "job", "label": "Job"}]
        + [{"key": s, "label": S(s).label.split(" (")[0]} for s in order],
    )
    src = Counter(apps.values_list("source", flat=True))
    source_rows = [
        {"source": "Application form", "applications": sum(n for k, n in src.items() if k != "hira_chat")},
        {"source": "HIRA chat", "applications": src.get("hira_chat", 0)},
    ]
    source = _section(
        "source",
        "Applications by source",
        "The application form compared with Apply with HIRA.",
        "bar",
        "source",
        [{"key": "applications", "label": "Applications"}],
        source_rows if sum(r["applications"] for r in source_rows) else [],
    )
    tth_rows = _time_to_hire(apps, today)
    tth = _section(
        "time_to_hire",
        "Time to hire",
        "Median days from application to Employee, by month of hire.",
        "line",
        "month",
        [{"key": "days", "label": "Median days"}],
        tth_rows if any(r["hires"] for r in tth_rows) else [],
        columns=[
            {"key": "month", "label": "Month"},
            {"key": "days", "label": "Median days"},
            {"key": "hires", "label": "Hires"},
        ],
    )

    timeline = [
        {
            "id": str(iv.id),
            "starts_at": iv.starts_at.isoformat(),
            "ends_at": iv.ends_at.isoformat() if iv.ends_at else None,
            "candidate": _label(iv.application),
            "job": iv.application.job.title,
            "round": iv.round.name,
            "mode": iv.mode,
        }
        for iv in todays[:10]
    ]
    my_jobs = [
        {
            "id": str(j.id),
            "title": j.title,
            "status": j.status,
            "status_label": j.get_status_display(),
            "applications": j.n,
            "new": apps.filter(job=j, status=S.APPLIED).count(),
        }
        for j in jobs.annotate(n=Count("applications")).order_by("-created_at")[:8]
    ]
    recent = [
        {
            "id": str(e.id),
            "at": e.created_at.isoformat(),
            "title": f"{_label(e.application)} moved to {S(e.to_status).label}",
            "link": f"/recruiter/jobs/{e.application.job_id}/board",
        }
        for e in ApplicationEvent.objects.filter(application__in=apps)
        .select_related("application", "application__job", "application__candidate")
        .order_by("-created_at")[:8]
    ]
    return {
        "kpis": kpis,
        "needs": needs[:NEEDS_LIMIT],
        "charts": [funnel, source, tth],
        "recent": recent,
        "extra": {"today": timeline, "jobs": my_jobs, "new_this_week": this_new, "new_last_week": last_new},
    }


def _time_to_hire(apps, today):
    from applications.models import ApplicationEvent
    from applications.models import ApplicationStatus as S

    months = _months(today, 6)
    start = _day_start(months[0])
    by_month = defaultdict(list)
    for hired, applied in ApplicationEvent.objects.filter(
        application__in=apps, to_status=S.HIRED, created_at__gte=start
    ).values_list("created_at", "application__created_at"):
        if applied and hired >= applied:
            by_month[ist(hired).date().replace(day=1)].append((hired - applied).total_seconds() / 86400)
    return [
        {
            "month": _month_label(m),
            "days": round(median(by_month[m]), 1) if by_month.get(m) else None,
            "hires": len(by_month.get(m, [])),
        }
        for m in months
    ]


# ---------------------------------------------------------------- HR
def hr(user, now) -> dict:
    from applications.models import Application, ApplicationEvent
    from applications.models import ApplicationStatus as S
    from hr import compliance
    from hr import leave as engine
    from hr.documents import summary as doc_summary
    from hr.models import DocStatus, Employee, OnboardingDocument
    from interviews.models import InterviewStatus
    from offers.models import ApprovalStep, Offer, OfferStatus

    today = today_ist(now)
    in_round = Application.objects.filter(status=S.HR_ROUND).count()
    pending_offers = Offer.objects.filter(status=OfferStatus.PENDING_APPROVAL).select_related(
        "application", "application__job", "application__candidate"
    )
    awaiting = Offer.objects.filter(status=OfferStatus.SENT).count()
    docs = OnboardingDocument.objects.filter(
        status=DocStatus.SUBMITTED, application__status=S.ONBOARDING
    ).select_related("application", "application__candidate", "application__job")
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    joining = Employee.objects.filter(joined_on__gte=month_start, joined_on__lt=next_month)
    flags = compliance.compliance_flags(today, now)
    offers_sent = Offer.objects.filter(sent_at__isnull=False)
    sent_this, sent_last = _flow(offers_sent, "sent_at", now)

    kpis = [
        _kpi("hr_round", "In HR round", in_round, link="/hr/pipeline?stage=hr_round"),
        _kpi("offers_pending", "Offers pending approval", pending_offers.count(), link="/offers"),
        _kpi("offers_awaiting", "Offers awaiting candidate", awaiting, link="/offers"),
        _kpi("documents", "Documents to review", docs.count(), link="/hr/pipeline?stage=onboarding"),
        _kpi("joining", "Joining this month", joining.count(), link="/team-calendar"),
        _kpi("compliance", "Compliance flags", len(flags), link="/hr/compliance"),
    ]

    needs = []
    selected = Application.objects.filter(status=S.SELECTED).select_related("job", "candidate")
    for app in selected.exclude(
        interviews__status__in=(InterviewStatus.PENDING, InterviewStatus.SCHEDULED)
    ).order_by("updated_at")[:3]:
        needs.append(
            _need(
                "schedule_hr_round",
                app.id,
                _label(app),
                f"HR round to schedule for {app.job.title}",
                f"/hr/pipeline/{app.id}",
            )
        )
    for offer in pending_offers.filter(approval_step=ApprovalStep.HR).order_by("created_at")[:3]:
        a = offer.application
        needs.append(
            _need(
                "offer_approval",
                offer.id,
                _label(a),
                f"Offer for {a.job.title} waiting for your approval",
                f"/offers/{offer.id}",
            )
        )
    for doc in docs.order_by("uploaded_at")[:3]:
        a = doc.application
        needs.append(
            _need(
                "document_review",
                doc.id,
                _label(a),
                f"{doc.get_kind_display()} to review",
                f"/hr/pipeline/{a.id}",
                document=doc.get_kind_display(),
            )
        )
    for app in Application.objects.filter(status=S.ONBOARDING).select_related("job", "candidate")[:40]:
        s = doc_summary(app)
        if s["total"] and s["ready"]:
            needs.append(
                _need(
                    "complete_onboarding",
                    app.id,
                    _label(app),
                    f"Every document is ready: {app.job.title}",
                    f"/hr/pipeline/{app.id}",
                )
            )
            if sum(n["kind"] == "complete_onboarding" for n in needs) >= 2:
                break
    from hr.views import leave_dict

    for req in engine.needs_attention().filter(escalated=True).exclude(employee__user=user)[:3]:
        needs.append(
            _need(
                "leave",
                req.id,
                req.employee.name,
                f"Escalated {req.leave_type.name.lower()}, "
                f"{engine.fmt_days(req.days)} from {req.start:%d %b}",
                "/leave/approvals",
                warnings=leave_dict(req, user).get("warnings", []),
            )
        )

    # Charts
    months = _months(today, 6)
    acc_rows = []
    for m in months:
        end = (m + timedelta(days=32)).replace(day=1)
        decided = Offer.objects.filter(responded_at__gte=_day_start(m), responded_at__lt=_day_start(end))
        acc = decided.filter(status=OfferStatus.ACCEPTED).count()
        dec = decided.filter(status=OfferStatus.DECLINED).count()
        acc_rows.append(
            {
                "month": _month_label(m),
                "rate": round(100 * acc / (acc + dec)) if acc + dec else None,
                "accepted": acc,
                "declined": dec,
            }
        )
    acceptance = _section(
        "acceptance",
        "Offer acceptance rate",
        "Accepted offers as a share of offers answered, by month.",
        "line",
        "month",
        [{"key": "rate", "label": "Accepted (%)"}],
        acc_rows if any(r["accepted"] + r["declined"] for r in acc_rows) else [],
        columns=[
            {"key": "month", "label": "Month"},
            {"key": "rate", "label": "Accepted (%)"},
            {"key": "accepted", "label": "Accepted"},
            {"key": "declined", "label": "Declined"},
        ],
    )
    doc_counts = Counter(
        OnboardingDocument.objects.filter(application__status=S.ONBOARDING).values_list("status", flat=True)
    )
    onboarding = _section(
        "onboarding",
        "Onboarding documents",
        "Where the joining documents of everyone at Onboarding stand.",
        "bar",
        "status",
        [{"key": "documents", "label": "Documents"}],
        [{"status": DocStatus(s).label, "documents": doc_counts.get(s, 0)} for s in DocStatus.values]
        if doc_counts
        else [],
    )
    join_rows = []
    hires = ApplicationEvent.objects.filter(to_status=S.HIRED, created_at__gte=_day_start(months[0]))
    by_month = defaultdict(list)
    for app_id, hired_at in hires.values_list("application_id", "created_at"):
        offer = (
            Offer.objects.filter(application_id=app_id, sent_at__isnull=False).order_by("-sent_at").first()
        )
        if offer and hired_at >= offer.sent_at:
            by_month[ist(hired_at).date().replace(day=1)].append(
                (hired_at - offer.sent_at).total_seconds() / 86400
            )
    for m in months:
        vals = by_month.get(m, [])
        join_rows.append(
            {"month": _month_label(m), "days": round(median(vals), 1) if vals else None, "joiners": len(vals)}
        )
    to_join = _section(
        "offer_to_joining",
        "Time from offer to joining",
        "Median days from sending the offer to Employee.",
        "line",
        "month",
        [{"key": "days", "label": "Median days"}],
        join_rows if any(r["joiners"] for r in join_rows) else [],
        columns=[
            {"key": "month", "label": "Month"},
            {"key": "days", "label": "Median days"},
            {"key": "joiners", "label": "Joiners"},
        ],
    )
    joiners = [
        {"id": str(e.id), "name": e.name, "designation": e.designation, "joined_on": e.joined_on.isoformat()}
        for e in Employee.objects.filter(
            joined_on__gte=today - timedelta(days=7), joined_on__lt=today + timedelta(days=45)
        )
        .select_related("user")
        .order_by("joined_on")[:10]
    ]
    return {
        "kpis": kpis,
        "needs": needs[:NEEDS_LIMIT],
        "charts": [acceptance, onboarding, to_join],
        "recent": _recent_notifications(user),
        "extra": {"joiners": joiners, "offers_sent_this_week": sent_this, "offers_sent_last_week": sent_last},
    }


# ---------------------------------------------------------------- manager
def _team(user):
    from hr.models import Employee

    return Employee.objects.filter(manager__user=user, user__is_active=True).select_related("user")


def manager(user, now) -> dict:
    from hr import attendance
    from hr import leave as engine
    from hr.models import AttendanceRecord, LeaveRequest, LeaveStatus
    from hr.views import leave_dict
    from interviews.models import InterviewAssignment, InterviewStatus, Scorecard
    from payroll.models import PayrollRun, RunStatus
    from performance.models import CycleStatus, Review, ReviewStatus

    today = today_ist(now)
    team = list(_team(user))
    team_ids = [e.id for e in team]
    recs = AttendanceRecord.objects.filter(employee_id__in=team_ids, date=today)
    on_leave = LeaveRequest.objects.filter(
        employee_id__in=team_ids, status=LeaveStatus.APPROVED, start__lte=today, end__gte=today
    ).values_list("employee_id", flat=True)
    on_leave = set(on_leave)
    checked = {r.employee_id: r for r in recs if r.check_in}
    presence = {
        "office": sum(1 for r in checked.values() if r.mode == "office"),
        "remote": sum(1 for r in checked.values() if r.mode == "remote"),
        "on_leave": len(on_leave),
        "absent": sum(1 for e in team if e.id not in checked and e.id not in on_leave),
        "people": [
            {
                "name": e.name,
                "state": "on_leave"
                if e.id in on_leave
                else (checked[e.id].mode if e.id in checked else "absent"),
                "first_login": ist(checked[e.id].check_in).strftime("%H:%M") if e.id in checked else None,
            }
            for e in team
        ],
    }
    leave = list(engine.approvals_for(user)[:5])
    regs = list(attendance.regularisations_for(user)[:4])
    score_due = (
        InterviewAssignment.objects.filter(
            interviewer=user,
            status="assigned",
            interview__ends_at__lt=now,
            interview__status__in=(InterviewStatus.SCHEDULED, InterviewStatus.COMPLETED),
        )
        .exclude(interview__in=Scorecard.objects.filter(interviewer=user).values("interview"))
        .select_related("interview__application__job")
    )
    reviews = Review.objects.filter(
        employee_id__in=team_ids,
        cycle__status=CycleStatus.OPEN,
        status__in=(ReviewStatus.SELF_DONE, ReviewStatus.RETURNED, ReviewStatus.NOT_STARTED),
    ).select_related("employee", "employee__user", "cycle")
    drafts = PayrollRun.objects.filter(manager__user=user, status=RunStatus.DRAFT).order_by("-month")
    approved_this, approved_last = _flow(
        LeaveRequest.objects.filter(employee_id__in=team_ids, status=LeaveStatus.APPROVED), "decided_at", now
    )

    kpis = [
        _kpi("team", "Team members", len(team), link="/team/insights"),
        _kpi("present", "Checked in today", presence["office"] + presence["remote"], link="/attendance"),
        _kpi("on_leave", "On leave today", presence["on_leave"], link="/team-calendar"),
        _kpi("approvals", "Approvals waiting", len(leave) + len(regs), link="/leave/approvals"),
        _kpi("leave_approved", "Leave approved this week", approved_this, approved_last),
        _kpi(
            "reviews_due",
            "Reviews due",
            reviews.exclude(status=ReviewStatus.NOT_STARTED).count(),
            link="/performance",
        ),
    ]
    needs = []
    for req in leave:
        d = leave_dict(req, user)
        needs.append(
            _need(
                "leave",
                req.id,
                req.employee.name,
                f"{req.leave_type.name}, {engine.fmt_days(req.days)} from {req.start:%d %b}",
                "/leave/approvals",
                warnings=d.get("warnings", []),
            )
        )
    for reg in regs:
        needs.append(
            _need(
                "regularisation",
                reg.id,
                reg.employee.name,
                f"Attendance correction for {reg.date:%d %b}: {reg.check_in:%H:%M} to {reg.check_out:%H:%M}",
                "/leave/approvals",
            )
        )
    for asg in score_due[:3]:
        needs.append(
            _need(
                "scorecard_due",
                asg.interview_id,
                f"Scorecard for {asg.interview.application.job.title}",
                "Your technical interview has ended; your scorecard is still open",
                f"/interviews/{asg.interview_id}/scorecard",
            )
        )
    for rv in reviews.exclude(status=ReviewStatus.NOT_STARTED)[:3]:
        needs.append(
            _need(
                "review_due",
                rv.id,
                rv.employee.name,
                f"Review for {rv.cycle.name}: {rv.get_status_display()}",
                f"/performance/reviews/{rv.id}",
            )
        )
    for run in drafts[:1]:
        needs.append(
            _need(
                "payroll_draft",
                run.id,
                f"Payroll for {run.month:%B %Y}",
                "Draft to prepare and submit to HR",
                "/payroll",
            )
        )

    # Charts: attendance heatmap (last 4 weeks), hours trend (14 days), leave usage (this year).
    start = today - timedelta(days=27)
    days = [start + timedelta(days=i) for i in range(28)]
    by_day = defaultdict(lambda: {"present": 0, "remote": 0})
    hours = defaultdict(list)
    for r in AttendanceRecord.objects.filter(employee_id__in=team_ids, date__gte=start, date__lte=today):
        if r.check_in:
            by_day[r.date]["remote" if r.mode == "remote" else "present"] += 1
            if r.check_out:
                hours[r.date].append((r.check_out - r.check_in).total_seconds() / 3600)
    heat = [
        {
            "date": d.strftime("%d %b"),
            "weekday": d.strftime("%a"),
            "present": by_day[d]["present"],
            "remote": by_day[d]["remote"],
            "team": len(team),
        }
        for d in days
    ]
    heat_section = _section(
        "attendance",
        "Team attendance, last 4 weeks",
        "People checked in each day (office and remote).",
        "bar",
        "date",
        [{"key": "present", "label": "Office"}, {"key": "remote", "label": "Remote"}],
        heat if any(r["present"] + r["remote"] for r in heat) else [],
        columns=[
            {"key": "date", "label": "Date"},
            {"key": "weekday", "label": "Day"},
            {"key": "present", "label": "Office"},
            {"key": "remote", "label": "Remote"},
        ],
    )
    trend = [
        {
            "date": d.strftime("%d %b"),
            "hours": round(sum(hours[d]) / len(hours[d]), 1) if hours.get(d) else None,
        }
        for d in days[-14:]
    ]
    hours_section = _section(
        "hours",
        "Average hours per day",
        "Average hours between check-in and check-out across the team.",
        "line",
        "date",
        [{"key": "hours", "label": "Hours"}],
        trend if any(r["hours"] for r in trend) else [],
    )
    usage = (
        LeaveRequest.objects.filter(
            employee_id__in=team_ids, status=LeaveStatus.APPROVED, start__year=today.year
        )
        .values("leave_type__name")
        .annotate(days=Sum("days"))
        .order_by("leave_type__name")
    )
    usage_rows = [{"type": u["leave_type__name"], "days": float(u["days"] or 0)} for u in usage]
    usage_section = _section(
        "leave_usage",
        "Leave used this year",
        "Approved leave days by type for your team.",
        "bar",
        "type",
        [{"key": "days", "label": "Days"}],
        usage_rows,
    )
    # Week calendar with clashes (two or more people away the same day).
    week_start = today - timedelta(days=today.weekday())
    week = [week_start + timedelta(days=i) for i in range(7)]
    away = LeaveRequest.objects.filter(
        employee_id__in=team_ids,
        status__in=(LeaveStatus.APPROVED, LeaveStatus.PENDING),
        start__lte=week[-1],
        end__gte=week[0],
    ).select_related("employee", "employee__user")
    calendar = []
    for d in week:
        people = [
            {"name": r.employee.name, "pending": r.status == LeaveStatus.PENDING}
            for r in away
            if r.start <= d <= r.end
        ]
        calendar.append({"date": d.isoformat(), "away": people, "clash": len(people) >= 2})
    return {
        "kpis": kpis,
        "needs": needs[:NEEDS_LIMIT],
        "charts": [heat_section, hours_section, usage_section],
        "recent": _recent_notifications(user),
        "extra": {"presence": presence, "week": calendar, "jobs": _assigned_jobs(user)},
    }


def _assigned_jobs(user) -> list[dict]:
    """Published jobs this hiring manager is assigned to, newest first, so the dashboard can link
    straight to each job's board and candidates (D-172). Scoping comes from `visible_jobs`."""
    from django.db.models import Q

    from applications.models import ApplicationStatus as S
    from jobs.services import visible_jobs

    jobs = (
        visible_jobs(user, with_counts=False)
        .annotate(
            n=Count("applications", distinct=True),
            fresh=Count("applications", filter=Q(applications__status=S.APPLIED), distinct=True),
        )
        .order_by("-created_at")[:8]
    )
    return [
        {
            "id": str(j.id),
            "title": j.title,
            "status": j.status,
            "status_label": j.get_status_display(),
            "applications": j.n,
            "new": j.fresh,
        }
        for j in jobs
    ]


# ---------------------------------------------------------------- employee
def employee(user, now) -> dict:
    from hr.models import AttendanceRecord, Employee, Holiday, OnboardingTask
    from performance.models import CycleStatus, Review, ReviewStatus

    today = today_ist(now)
    emp = Employee.objects.filter(user=user).select_related("location").first()
    if emp is None:
        return {
            "kpis": [],
            "needs": [],
            "charts": [],
            "recent": _recent_notifications(user),
            "extra": {"has_employee": False},
        }
    month_start = today.replace(day=1)
    recs = list(AttendanceRecord.objects.filter(employee=emp, date__gte=month_start, date__lte=today))
    present = sum(1 for r in recs if r.check_in)
    hours = [((r.check_out - r.check_in).total_seconds() / 3600) for r in recs if r.check_in and r.check_out]
    tasks = OnboardingTask.objects.filter(employee=emp, done_at__isnull=True, owner=user).order_by("due_on")
    review = (
        Review.objects.filter(employee=emp, cycle__status=CycleStatus.OPEN).select_related("cycle").first()
    )
    holidays = [
        {"date": h.date.isoformat(), "name": h.name}
        for h in Holiday.objects.filter(location=emp.location, date__gte=today).order_by("date")[:4]
    ]
    kpis = [
        _kpi("days_present", "Days checked in this month", present, link="/attendance"),
        _kpi(
            "avg_hours",
            "Average hours this month",
            round(sum(hours) / len(hours), 1) if hours else 0,
            link="/worktime",
        ),
        _kpi("late", "Late check-ins this month", sum(1 for r in recs if r.late), link="/attendance"),
        _kpi("tasks", "Onboarding tasks open", tasks.count(), link="/welcome"),
    ]
    needs = []
    for t in tasks[:4]:
        needs.append(
            _need("onboarding_task", t.id, t.title, f"Due {t.due_on:%d %b}", "/welcome", task_kind=t.kind)
        )
    if review and review.status in (ReviewStatus.NOT_STARTED,):
        needs.append(
            _need(
                "self_review",
                review.id,
                f"Self-review for {review.cycle.name}",
                f"Due {review.cycle.self_review_due:%d %b}",
                f"/performance/reviews/{review.id}",
            )
        )
    missed = [r for r in recs if r.missing_checkout and not r.regularised][:2]
    for r in missed:
        needs.append(
            _need(
                "missed_checkout",
                r.id,
                f"Missed check-out on {r.date:%d %b}",
                "Ask for a correction",
                "/attendance",
            )
        )
    days = [month_start + timedelta(days=i) for i in range((today - month_start).days + 1)]
    by_date = {r.date: r for r in recs}
    rows = [
        {
            "date": d.strftime("%d %b"),
            "hours": round((by_date[d].check_out - by_date[d].check_in).total_seconds() / 3600, 1)
            if d in by_date and by_date[d].check_in and by_date[d].check_out
            else None,
        }
        for d in days
    ]
    chart = _section(
        "my_hours",
        "Your hours this month",
        "Hours between check-in and check-out each day.",
        "bar",
        "date",
        [{"key": "hours", "label": "Hours"}],
        rows if hours else [],
    )
    return {
        "kpis": kpis,
        "needs": needs[:NEEDS_LIMIT],
        "charts": [chart],
        "recent": _recent_notifications(user),
        "extra": {
            "has_employee": True,
            "holidays": holidays,
            "review": {
                "id": str(review.id),
                "cycle": review.cycle.name,
                "status": review.status,
                "status_label": review.get_status_display(),
            }
            if review
            else None,
            "onboarding": tasks.exists(),
        },
    }


# ---------------------------------------------------------------- candidate
def candidate(user, now) -> dict:
    from applications.models import Application
    from applications.models import ApplicationStatus as S
    from hr.models import DocStatus, OnboardingDocument
    from interviews.models import Interview, InterviewStatus
    from offers.models import Offer, OfferStatus

    apps = Application.objects.filter(candidate=user).select_related("job")
    active = apps.exclude(status__in=(S.REJECTED, S.WITHDRAWN, S.HIRED))
    upcoming = Interview.objects.filter(
        application__candidate=user, status=InterviewStatus.SCHEDULED, starts_at__gte=now
    ).count()
    to_pick = Interview.objects.filter(
        application__candidate=user, status=InterviewStatus.PENDING
    ).select_related("application__job")
    offers = Offer.objects.filter(application__candidate=user, status=OfferStatus.SENT).select_related(
        "application__job"
    )
    docs = OnboardingDocument.objects.filter(
        application__candidate=user,
        application__status=S.ONBOARDING,
        status__in=(DocStatus.PENDING, DocStatus.REUPLOAD),
    )
    this_apps, last_apps = _flow(apps, "created_at", now)
    kpis = [
        _kpi("active", "Active applications", active.count(), link="/candidate#applications"),
        _kpi("applied_week", "Applied this week", this_apps, last_apps),
        _kpi("interviews", "Upcoming interviews", upcoming, link="/candidate#interviews"),
        _kpi("offers", "Offers to answer", offers.count(), link="/candidate#offers"),
    ]
    needs = []
    for iv in to_pick[:3]:
        needs.append(
            _need(
                "pick_slot",
                iv.id,
                f"Pick an interview slot for {iv.application.job.title}",
                "HIRA offered times that suit the panel",
                "/candidate#interviews",
            )
        )
    for o in offers[:2]:
        needs.append(
            _need(
                "offer",
                o.id,
                f"Offer for {o.application.job.title}",
                f"Answer by {o.expires_on:%d %b}",
                f"/candidate/offers/{o.id}",
            )
        )
    if docs.exists():
        needs.append(
            _need(
                "documents",
                "documents",
                "Upload your joining documents",
                f"{docs.count()} still to upload",
                "/candidate/onboarding",
            )
        )
    return {"kpis": kpis, "needs": needs, "charts": [], "recent": _recent_notifications(user), "extra": {}}


# ---------------------------------------------------------------- admin
def admin(user, now) -> dict:
    from ai.models import AICall, AISettings
    from core.models import AuditLog
    from notifications.models import EmailOutbox, EmailStatus
    from payroll.models import AnomalyFlag, FlagStatus, PayrollRun, RunStatus

    today = today_ist(now)
    day = _day_start(today)
    by_role = dict(User.objects.filter(is_active=True).values_list("role").annotate(n=Count("pk")))
    active_today = User.objects.filter(last_login__gte=day).count()
    failed = AuditLog.objects.filter(action__in=("auth.login_failed", "auth.login_locked"))
    failed_today = failed.filter(created_at__gte=day).count()
    failed_this, failed_last = _flow(failed, "created_at", now)
    emails_today = EmailOutbox.objects.filter(created_at__gte=day)
    month_calls = AICall.objects.filter(created_at__gte=_day_start(today.replace(day=1)))
    cost = float(month_calls.aggregate(c=Sum("cost_inr"))["c"] or 0)
    settings = AISettings.objects.first()
    cap = float(settings.monthly_budget_inr) if settings else 0.0
    open_flags = AnomalyFlag.objects.filter(status=FlagStatus.OPEN).select_related("run", "run__manager")
    awaiting = (
        PayrollRun.objects.filter(status=RunStatus.APPROVED).select_related("manager").order_by("month")
    )
    failed_emails = EmailOutbox.objects.filter(status=EmailStatus.FAILED).order_by("-created_at")

    kpis = [
        _kpi("users", "Active accounts", sum(by_role.values()), link="/admin/staff"),
        _kpi("active_today", "Signed in today", active_today),
        _kpi("failed_logins", "Failed sign-ins today", failed_today, link="/admin/audit"),
        _kpi(
            "emails_sent",
            "Emails sent today",
            emails_today.filter(status=EmailStatus.SENT).count(),
            link="/admin/outbox",
        ),
        _kpi(
            "emails_failed",
            "Emails failed today",
            emails_today.filter(status=EmailStatus.FAILED).count(),
            link="/admin/outbox",
        ),
        _kpi("ai_requests", "AI requests this month", month_calls.count(), link="/admin/ai"),
        _kpi("ai_cost", "AI cost this month (INR)", round(cost, 2), link="/admin/ai"),
        _kpi("anomalies", "Open payroll anomalies", open_flags.count(), link="/payroll"),
    ]
    needs = []
    for run in awaiting[:3]:
        who = run.manager.name if run.manager_id else "People without a manager"
        needs.append(
            _need(
                "payroll_finalise",
                run.id,
                f"Payroll {run.month:%B %Y}: {who}",
                "Approved by HR, waiting for you to finalise and lock",
                "/payroll",
            )
        )
    for flag in open_flags[:3]:
        needs.append(
            _need("anomaly", flag.id, f"Payroll flag, {flag.run.month:%B %Y}", flag.message[:120], "/payroll")
        )
    from hr.people import unassigned_employees

    unassigned = list(unassigned_employees().order_by("user__full_name")[:50])
    if unassigned:
        n = unassigned_employees().count()
        needs.insert(
            0,
            _need(
                "unassigned_employees",
                "all",
                f"{n} {'employee has' if n == 1 else 'employees have'} no reporting manager",
                "Their leave and attendance requests go to their HR contact until you assign one.",
                "/admin/staff?unassigned=1",
                employees=[
                    {
                        "id": str(e.user_id),
                        "name": e.name,
                        "department": e.department.name,
                        "department_id": str(e.department_id),
                    }
                    for e in unassigned
                ],
                count=n,
            ),
        )
    for mail in failed_emails[:2]:
        needs.append(
            _need(
                "failed_email",
                mail.id,
                f"Email failed: {mail.subject[:60]}",
                (mail.last_error or "Delivery failed")[:120],
                "/admin/outbox",
            )
        )

    start = today - timedelta(days=13)
    days = [start + timedelta(days=i) for i in range(14)]
    logins = Counter(
        ist(at).date()
        for at in AuditLog.objects.filter(action="auth.login", created_at__gte=_day_start(start)).values_list(
            "created_at", flat=True
        )
    )
    fails = Counter(
        ist(at).date()
        for at in failed.filter(created_at__gte=_day_start(start)).values_list("created_at", flat=True)
    )
    login_rows = [
        {"date": d.strftime("%d %b"), "logins": logins.get(d, 0), "failed": fails.get(d, 0)} for d in days
    ]
    calls = defaultdict(lambda: [0, 0.0])
    for at, c in AICall.objects.filter(created_at__gte=_day_start(start)).values_list(
        "created_at", "cost_inr"
    ):
        calls[ist(at).date()][0] += 1
        calls[ist(at).date()][1] += float(c or 0)
    ai_rows = [
        {"date": d.strftime("%d %b"), "requests": calls[d][0], "cost": round(calls[d][1], 2)} for d in days
    ]
    mails = defaultdict(Counter)
    for at, st in EmailOutbox.objects.filter(created_at__gte=_day_start(start)).values_list(
        "created_at", "status"
    ):
        mails[ist(at).date()][st] += 1
    mail_rows = [
        {
            "date": d.strftime("%d %b"),
            "sent": mails[d]["sent"],
            "failed": mails[d]["failed"],
            "held": mails[d]["held"],
        }
        for d in days
    ]
    charts = [
        _section(
            "logins",
            "Sign-ins per day",
            "Successful and failed sign-ins over the last two weeks.",
            "line",
            "date",
            [{"key": "logins", "label": "Signed in"}, {"key": "failed", "label": "Failed"}],
            login_rows if any(r["logins"] + r["failed"] for r in login_rows) else [],
        ),
        _section(
            "ai",
            "AI usage and cost",
            "HIRA's AI requests and estimated cost (INR) per day.",
            "bar",
            "date",
            [{"key": "requests", "label": "Requests"}, {"key": "cost", "label": "Cost (INR)"}],
            ai_rows if any(r["requests"] for r in ai_rows) else [],
        ),
        _section(
            "email",
            "Email delivery",
            "Emails sent, held and failed per day.",
            "bar",
            "date",
            [
                {"key": "sent", "label": "Sent"},
                {"key": "held", "label": "Held"},
                {"key": "failed", "label": "Failed"},
            ],
            mail_rows if any(r["sent"] + r["failed"] + r["held"] for r in mail_rows) else [],
        ),
    ]
    recent = [
        {
            "id": str(a.id),
            "at": a.created_at.isoformat(),
            "title": f"{a.action}{' by ' + a.actor.full_name if a.actor_id else ''}",
            "link": "/admin/audit",
        }
        for a in AuditLog.objects.select_related("actor").order_by("-created_at")[:8]
    ]
    return {
        "kpis": kpis,
        "needs": needs[:NEEDS_LIMIT],
        "charts": charts,
        "recent": recent,
        "extra": {
            "users_by_role": by_role,
            "inactive_users": User.objects.filter(is_active=False).count(),
            "ai_cost": round(cost, 2),
            "ai_cap": cap,
            "failed_logins_this_week": failed_this,
            "failed_logins_last_week": failed_last,
        },
    }


BUILDERS = {
    Role.RECRUITER: recruiter,
    Role.HR: hr,
    Role.MANAGER: manager,
    Role.EMPLOYEE: employee,
    Role.CANDIDATE: candidate,
    Role.ADMIN: admin,
}


def home(user, now=None) -> dict:
    now = now or timezone.now()
    data = BUILDERS[user.role](user, now)
    return {"role": user.role, "today": today_ist(now).isoformat(), **data}
