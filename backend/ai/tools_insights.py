# ruff: noqa: E501  (tool descriptions are the model-facing text; kept on one line each)
"""Prompt 11 tools: manager insights, performance drafts, payroll approvals and the admin audit agent.

- Managers (agent "performance"): approved team reports (a fixed list, never a query), workload signals
  with their usual ranges, pending approvals, SMART goal drafts and a draft review comment. Own direct
  reports only. HIRA never rates, never changes a rating and never approves anything.
- Employees: their own goals, their own review once HR approved it, their own workload signals.
- HR and admin (agent "payroll"): the payroll approval queue with its anomaly flags (read only).
- Admin (agent "admin"): approved audit report templates and an account deactivation card.
"""

import re

from .tools import Ctx, Tool, ToolDenied, ToolInvalid, _today, obj, register

PERSON = {"type": "string", "maxLength": 120}
REPORT_WORDS = {
    "team_attendance": r"attendance|present|absent|late check",
    "overtime_trend": r"overtime|extra hours|long hours",
    "late_logouts": r"late logout|logouts? after|late night|logged out late",
    "leave_not_taken": r"not taken|no leave|hasn.?t taken|haven.?t taken|without leave|leave gap",
    "team_leave": r"leave taken|took leave|leave days|how much leave",
    "goal_progress": r"goal|progress|review status",
    "headcount": r"team members|who is in my team|headcount|my reports|team size",
}


def _pick_report(text: str) -> str | None:
    text = (text or "").lower()
    for key, pattern in REPORT_WORDS.items():
        if re.search(pattern, text):
            return key
    return None


def _report_person(ctx: Ctx, person: str):
    """One of the manager's own direct reports, by name words (never anyone else)."""
    from performance import services

    words = [w for w in re.findall(r"[a-z]+", (person or "").lower()) if len(w) > 2]
    team = list(services.team(ctx.user))
    if services.is_hr(ctx.user):
        from hr.models import Employee

        team = list(Employee.objects.filter(user__is_active=True).select_related("user", "manager__user"))
    found = [e for e in team if any(w in e.name.lower().split() for w in words)]
    if not found:
        raise ToolDenied("That person is not one of your direct reports.")
    if len(found) > 1:
        raise ToolInvalid("More than one person matches. Give the full name.")
    return found[0]


# ---------------------------------------------------------------- managers
def run_team_report(ctx: Ctx, args: dict) -> dict:
    from performance import insights

    report = args.get("report") or _pick_report(ctx.message)
    if report not in insights.REPORTS:
        names = "; ".join(f"{r['title']}" for r in insights.catalogue())
        raise ToolInvalid(f"I can run only these team reports: {names}.")
    params = {k: args[k] for k in ("month", "months", "days") if args.get(k) not in (None, "")}
    result = insights.run_report(ctx.user, report, params)
    if not result["team_size"]:
        return {"summary": "You have no direct reports, so there is nothing to report.", "data": result}
    lines = "; ".join(
        ", ".join(f"{c}: {v}" for c, v in zip(result["columns"], row, strict=False))
        for row in result["rows"][:10]
    )
    return {
        "summary": f"{result['title']} ({result['explain']}) for your {result['team_size']} direct reports: {lines}. "
        "Open Team insights (/team/insights) for the table.",
        "data": result,
    }


def team_workload(ctx: Ctx, args: dict) -> dict:
    from performance import insights

    rows = insights.team_signals(ctx.user)
    if not rows:
        return {"summary": "You have no direct reports.", "data": []}
    parts = []
    for row in rows[:8]:
        above = [
            f"{s['label']}: {s['value']} (usual {s['usual_range']})" for s in row["signals"] if s["outside"]
        ]
        parts.append(
            f"{row['employee']['name']}: " + ("; ".join(above) if above else "all within the usual ranges")
        )
    return {
        "summary": "Workload signals (numbers and usual ranges only; not a judgement, and nothing happens "
        "automatically): " + " | ".join(parts) + ". Details on Team insights (/team/insights).",
        "data": rows,
    }


def pending_approvals(ctx: Ctx, args: dict) -> dict:
    from performance import insights

    p = insights.pending_approvals(ctx.user)
    return {
        "summary": (
            f"Waiting for you: {p['leave']} leave request(s) (/leave/approvals), {p['regularisations']} attendance "
            f"correction(s) (/attendance), {p['payroll_to_submit']} payroll run(s) to submit to HR (/payroll) and "
            f"{p['reviews_to_write']} review(s) to write (/performance)."
        ),
        "data": p,
    }


def suggest_goals(ctx: Ctx, args: dict) -> dict:
    from performance import services

    emp = _report_person(ctx, args["person"])
    out = services.suggest_goals(ctx.user, emp, args.get("focus") or "")
    text = "; ".join(
        f"{d['title']} (measure: {d['measure']}; target: {d['target']}; weight {d['weight']} %)"
        for d in out["drafts"]
    )
    return {
        "summary": f"Draft goals for {emp.name}: {text}. Drafts only: edit and save them on Performance (/performance).",
        "data": out,
    }


def draft_review_comment(ctx: Ctx, args: dict) -> dict:
    from performance import services

    emp = _report_person(ctx, args["person"])
    if not services.manages(ctx.user, emp):
        raise ToolDenied("Only the direct manager drafts the review comment.")
    cycle = services.current_cycle(_today())
    if cycle is None:
        raise ToolInvalid("There is no open review cycle.")
    review = services.review_for(emp, cycle)
    out = services.draft_manager_comment(ctx.user, review)
    return {
        "summary": f"Draft comment for {emp.name}'s {cycle.name} review: {out['comment']} "
        f"It is a draft for you to edit on /performance/reviews/{review.id}; the ratings are yours, HIRA does not rate.",
        "data": out,
    }


# ---------------------------------------------------------------- employees
def my_goals(ctx: Ctx, args: dict) -> dict:
    from performance import services
    from performance.models import Goal

    emp = ctx.need_employee()
    cycle = services.current_cycle(_today())
    if cycle is None:
        return {"summary": "There is no review cycle open.", "data": []}
    goals = list(Goal.objects.filter(employee=emp, cycle=cycle))
    if not goals:
        return {
            "summary": f"No goals are set for you in {cycle.name} yet; your manager sets them.",
            "data": [],
        }
    text = "; ".join(
        f"{g.title} ({g.progress} % of {g.target}, weight {g.weight} %, due {g.due_on.isoformat()})"
        for g in goals
    )
    return {
        "summary": f"Your goals for {cycle.name}: {text}.",
        "data": [services.goal_dict(g) for g in goals],
    }


def my_review(ctx: Ctx, args: dict) -> dict:
    from performance import services
    from performance.models import Review, ReviewStatus

    emp = ctx.need_employee()
    review = Review.objects.filter(employee=emp).select_related("cycle").order_by("-cycle__starts_on").first()
    if review is None:
        return {"summary": "You have no review yet.", "data": None}
    if review.status != ReviewStatus.APPROVED:
        return {
            "summary": f"Your {review.cycle.name} review is at: {review.get_status_display()}. You see the "
            "manager's ratings and comments once HR has approved it.",
            "data": {"status": review.status},
        }
    data = services.review_dict(review, ctx.user)
    part = data["manager_part"]
    return {
        "summary": f"Your {review.cycle.name} review (approved by HR): overall rating {part['rating']} out of 5. "
        f"Manager's comment: {part['comment']} (/performance/reviews/{review.id})",
        "data": {"rating": part["rating"], "cycle": review.cycle.name},
    }


def my_workload(ctx: Ctx, args: dict) -> dict:
    from performance import insights

    emp = ctx.need_employee()
    rows = insights.signals(emp)
    text = "; ".join(f"{s['label']}: {s['value']} (usual {s['usual_range']})" for s in rows)
    return {
        "summary": f"Your workload signals: {text}. These are the same numbers your manager sees.",
        "data": rows,
    }


# ---------------------------------------------------------------- payroll approvals (HR, admin)
def payroll_queue(ctx: Ctx, args: dict) -> dict:
    from payroll import services as payroll
    from payroll.models import AnomalyFlag

    runs = list(payroll.review_queue(ctx.user)[:10])
    if not runs:
        return {"summary": "No payroll is waiting for you.", "data": []}
    parts = []
    for run in runs:
        open_flags = AnomalyFlag.objects.filter(run=run, status="open").count()
        parts.append(
            f"{payroll.month_label(run.month)}, {run.manager.name if run.manager_id else 'people without a manager'}: "
            f"{run.get_status_display()}, {open_flags} open anomaly flag(s)"
        )
    return {
        "summary": "Payroll waiting: "
        + "; ".join(parts)
        + ". Decide each flag and approve on Payroll (/payroll); HIRA cannot approve.",
        "data": [{"id": str(r.id), "status": r.status} for r in runs],
    }


# ---------------------------------------------------------------- admin audit agent
def run_admin_report(ctx: Ctx, args: dict) -> dict:
    from accounts import admin_reports

    report = args.get("report") or _admin_pick(ctx.message)
    if report not in admin_reports.TEMPLATES:
        names = "; ".join(t["title"] for t in admin_reports.catalogue())
        raise ToolInvalid(f"I can run only these admin reports: {names}.")
    result = admin_reports.run(report, {"days": args.get("days")} if args.get("days") else {})
    rows = "; ".join(", ".join(str(v) for v in row) for row in result["rows"][:12])
    return {
        "summary": f"{result['title']}: {result['count']} row(s). {rows or 'Nothing to show.'} Open Admin reports (/admin/reports) for the table.",
        "data": result,
    }


ADMIN_WORDS = {
    "roles_changed": r"role",
    "failed_logins": r"fail\w* (?:log|sign)|login fail|sign.?in fail|locked",
    "no_login": r"no (?:log|sign)|not (?:logged|signed)|inactive|60 days|dormant",
    "ai_usage": r"\bai\b|usage|cost|spend|hira",
    "emails_failed": r"email",
    "deactivated": r"deactivated|disabled",
    "users_by_role": r"by role|access review|how many (?:users|accounts)",
    "payroll_monitoring": r"payroll|anomal|flags?|runs?",
}


def _admin_pick(text: str) -> str | None:
    text = (text or "").lower()
    order = [
        "deactivated",
        "failed_logins",
        "no_login",
        "emails_failed",
        "payroll_monitoring",
        "users_by_role",
        "roles_changed",
        "ai_usage",
    ]
    return next((k for k in order if re.search(ADMIN_WORDS[k], text)), None)


def prepare_deactivate(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from accounts.models import Role, User

    text = (args.get("person") or "").strip().lower()
    # Emails are redacted before anything reaches the model, so the address comes from the admin's own words.
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text) or re.search(
        r"[\w.+-]+@[\w-]+\.[\w.]+", (ctx.message or "").lower()
    )
    if email:
        people = list(User.objects.filter(email__iexact=email.group(0)))
    else:
        words = [
            w
            for w in re.findall(r"[a-z]+", text)
            if len(w) > 2 and w not in {"deactivate", "disable", "account", "user", "please", "the"}
        ]
        people = [
            u
            for u in User.objects.filter(is_active=True).exclude(role=Role.CANDIDATE)
            if words and all(w in u.full_name.lower() for w in words[:2])
        ]
    if not people:
        raise ToolInvalid("I could not find that account. Give the full name or the email address.")
    if len(people) > 1:
        raise ToolInvalid("More than one account matches. Give the email address.")
    person = people[0]
    if person.id == ctx.user.id:
        raise ToolDenied("You cannot deactivate your own account.")
    if person.role == Role.ADMIN:
        raise ToolDenied("Admin accounts are not deactivated from HIRA.")
    if not person.is_active:
        raise ToolInvalid(f"{person.full_name} is already deactivated.")
    reason = (args.get("reason") or "").strip()[:200] or "Access review"
    return (
        f"Deactivate {person.full_name} ({person.get_role_display()})? They are signed out everywhere and can no longer sign in.",
        {"user_id": str(person.id), "reason": reason},
    )


def execute_deactivate(user, args: dict, request=None) -> dict:
    from accounts.models import User
    from accounts.people import admin_update

    person = User.objects.filter(pk=args["user_id"]).first()
    if person is None:
        raise ToolInvalid("That account no longer exists.")
    if request is None:
        raise ToolDenied("Confirm the card in the app.")
    admin_update(request, person, {"is_active": False, "reason": args.get("reason", "")})
    return {"summary": f"{person.full_name} is deactivated and signed out."}


# ---------------------------------------------------------------- registry
register(
    Tool(
        "run_team_report",
        "Run one approved team report over the manager's own direct reports (never a free query): team_attendance (month), team_leave (months), overtime_trend (months), leave_not_taken, late_logouts (days), goal_progress, headcount. Use for: team attendance, overtime, overtime trend, late logouts, logged out late, leave taken, not taken leave, goal progress, team members, team report, report.",
        obj(
            {
                "report": {
                    "type": "string",
                    "enum": [
                        "team_attendance",
                        "team_leave",
                        "overtime_trend",
                        "leave_not_taken",
                        "late_logouts",
                        "goal_progress",
                        "headcount",
                    ],
                },
                "month": {"type": "string", "maxLength": 7},
                "months": {"type": "integer", "minimum": 1, "maximum": 12},
                "days": {"type": "integer", "minimum": 7, "maximum": 90},
            }
        ),
        "insights.team",
        ("performance",),
        handler=run_team_report,
    )
)
register(
    Tool(
        "team_workload_signals",
        "Workload signals for the manager's direct reports: overtime trend, consecutive long days, months since leave, late logouts, each with its usual range. Never a label. Use for: workload, signals, overworked, long days, burnout, stretched, too much work.",
        obj({}),
        "insights.team",
        ("performance",),
        handler=team_workload,
    )
)
register(
    Tool(
        "pending_approvals",
        "What is waiting for the manager: leave requests, attendance corrections, payroll to submit and reviews to write. Use for: pending, approvals, waiting for me, to do, todo, kya pending.",
        obj({}),
        "insights.team",
        ("performance",),
        handler=pending_approvals,
    )
)
register(
    Tool(
        "suggest_goals",
        "Draft SMART goals for one of the manager's direct reports (nothing is saved). Use for: smart goals, suggest goals, goal ideas, draft goals, set goals.",
        obj({"person": PERSON, "focus": {"type": "string", "maxLength": 120}}, ["person"]),
        "performance.goals",
        ("performance",),
        handler=suggest_goals,
    )
)
register(
    Tool(
        "draft_review_comment",
        "Draft the manager's review comment for a direct report from goal progress, attendance and the manager's notes. Never a rating; nothing is saved. Use for: review comment, draft comment, write the review, appraisal comment.",
        obj({"person": PERSON}, ["person"]),
        "performance.review",
        ("performance",),
        handler=draft_review_comment,
    )
)
register(
    Tool(
        "my_goals",
        "The person's own goals this cycle with progress. Use for: my goals, goals, targets, kpi.",
        obj({}),
        "performance.read",
        ("employee", "performance"),
        handler=my_goals,
    )
)
register(
    Tool(
        "my_review",
        "The person's own latest review: the status, and the rating and comment only after HR approved it. Use for: my review, my rating, appraisal, performance review, review result.",
        obj({}),
        "performance.read",
        ("employee", "performance"),
        handler=my_review,
    )
)
register(
    Tool(
        "my_workload_signals",
        "The person's own workload signals with usual ranges. Use for: my workload, my signals, my overtime, how much overtime.",
        obj({}),
        "insights.mine",
        ("employee",),
        handler=my_workload,
    )
)
register(
    Tool(
        "payroll_queue",
        "HR and admin: payroll runs waiting for approval or locking, with their open anomaly flags (read only). Use for: payroll approvals, payroll queue, anomalies, anomaly, flags, waiting payroll.",
        obj({}),
        "payroll.queue",
        ("payroll", "admin"),
        handler=payroll_queue,
    )
)
register(
    Tool(
        "run_admin_report",
        "Admin: run one approved audit report template: roles_changed, failed_logins, no_login, ai_usage, emails_failed, users_by_role, deactivated, payroll_monitoring. Use for: changed roles, role changes, failed logins, failed sign, payroll monitoring, by role, no login, logged in, not logged, sign in, 60 days, inactive users, emails failed, failed emails, access review, deactivated accounts, payroll runs, anomaly flags, report.",
        obj(
            {
                "report": {
                    "type": "string",
                    "enum": [
                        "roles_changed",
                        "failed_logins",
                        "no_login",
                        "ai_usage",
                        "emails_failed",
                        "users_by_role",
                        "deactivated",
                        "payroll_monitoring",
                    ],
                },
                "days": {"type": "integer", "minimum": 1, "maximum": 365},
            }
        ),
        "admin.reports",
        ("admin",),
        handler=run_admin_report,
    )
)
register(
    Tool(
        "propose_deactivate_user",
        "Admin: prepare deactivating one account for the admin to confirm (never on its own). Use for: deactivate, disable, disable account, switch off access, remove access.",
        obj({"person": PERSON, "reason": {"type": "string", "maxLength": 200}}, ["person"]),
        "users.update",
        ("admin",),
        kind="write",
        prepare=prepare_deactivate,
        execute=execute_deactivate,
        approval="The account is signed out everywhere; you can switch it back on from People.",
        intent=r"\b(deactivat\w*|disabl\w*|switch off|remove access|revoke access)\b",
    )
)
