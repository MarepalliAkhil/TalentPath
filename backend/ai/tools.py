"""The tool registry (Prompt 8). The only things a model can ask for, each with:

- a JSON schema (checked on the server; unknown fields are refused),
- a shared/policy.json action: the same action the matching screen uses, checked again for every call,
- ownership checks in the handler (your own leave, your direct reports, jobs you can see),
- a kind: "read" tools return only what the caller may see; "write" tools never run: they create a
  proposal card that the person must Confirm, and then the normal service runs with its normal rules
  (leave goes to the manager, stage moves follow the pipeline, so hiring and pay keep their approvals).

Only `my_payslip` may return pay figures, and only for the person's own finalised payslip (D-98).
"""

import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.utils import timezone

from core.policy import ANONYMOUS, allowed_principals

from .providers import ToolSpec


class ToolDenied(Exception):
    """Permission or ownership refused. The message is safe to show."""


class ToolInvalid(Exception):
    """Arguments failed validation. The message is safe to show."""


@dataclass
class Ctx:
    user: object
    request: object = None
    message: str = ""  # the person's own words this turn: write tools need them to ask for the change
    _employee: object = field(default=None, repr=False)
    _loaded: bool = False

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def employee(self):
        if not self._loaded:
            from hr.models import Employee

            self._employee = (
                Employee.objects.select_related("location", "department", "manager__user")
                .filter(user=self.user)
                .first()
            )
            self._loaded = True
        return self._employee

    def need_employee(self):
        if self.employee is None:
            raise ToolDenied("You have no employee record, so there is nothing to look up.")
        return self.employee


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    action: str
    agents: tuple
    kind: str = "read"  # "read" | "write"
    pay: bool = False
    handler: Callable | None = None  # read: (ctx, args) -> {"summary": str, "data": ...}
    prepare: Callable | None = None  # write: (ctx, args) -> (summary, args to store)
    execute: Callable | None = None  # write, after Confirm: (user, args, request) -> {"summary": str}
    approval: str = ""
    # Write tools: the person's own message must ask for this kind of change (Prompt 9), so instructions
    # hidden in a resume, job description or tool result cannot even prepare a card.
    intent: str = ""
    # The answer is checked for protected information (name, gender, age, college, location, photo).
    protected: bool = False

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)

    def allows(self, user) -> bool:
        principal = user.role if user is not None and user.is_authenticated else ANONYMOUS
        return principal in allowed_principals(self.action)


def obj(props: dict, required=()) -> dict:
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


DATE = {"type": "string", "format": "date"}
UUID = {"type": "string", "format": "uuid"}


def validate(schema: dict, args) -> dict:
    """A small JSON-schema check: object, string (maxLength, enum, date, uuid, month), integer, boolean."""
    if not isinstance(args, dict):
        raise ToolInvalid("Arguments must be an object.")
    props = schema.get("properties", {})
    unknown = set(args) - set(props)
    if unknown:
        raise ToolInvalid(f"Unknown field: {sorted(unknown)[0]}.")
    for name in schema.get("required", []):
        if args.get(name) in (None, ""):
            raise ToolInvalid(f"{name} is required.")
    out = {}
    for name, rule in props.items():
        if name not in args or args[name] is None:
            continue
        value = args[name]
        kind = rule.get("type")
        if kind == "string":
            if not isinstance(value, str):
                raise ToolInvalid(f"{name} must be text.")
            value = value.strip()
            if len(value) > rule.get("maxLength", 200):
                raise ToolInvalid(f"{name} is too long.")
            if "enum" in rule and value not in rule["enum"]:
                raise ToolInvalid(f"{name} must be one of: {', '.join(v or '(none)' for v in rule['enum'])}.")
            fmt = rule.get("format")
            if fmt == "date":
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise ToolInvalid(f"{name} must be a date like 2026-12-12.") from None
            if fmt == "uuid":
                try:
                    uuid.UUID(value)
                except ValueError:
                    raise ToolInvalid(f"{name} is not a valid id.") from None
            if fmt == "month" and not re.fullmatch(r"\d{4}-\d{2}", value):
                raise ToolInvalid(f"{name} must be a month like 2026-11.")
        elif kind == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ToolInvalid(f"{name} must be a whole number.")
            if not rule.get("minimum", -(10**9)) <= value <= rule.get("maximum", 10**9):
                raise ToolInvalid(f"{name} is out of range.")
        elif kind == "boolean" and not isinstance(value, bool):
            raise ToolInvalid(f"{name} must be true or false.")
        out[name] = value
    return out


def _today() -> date:
    from interviews.timeutil import today_ist

    return today_ist(timezone.now())


def _days(value) -> str:
    return f"{value:g}" if isinstance(value, float | int) else str(value)


# ---------------------------------------------------------------- read tools
def search_knowledge(ctx: Ctx, args: dict) -> dict:
    """Handbook, policies and FAQs the person may read (labels filtered before ranking).

    Prompt 10: the answer cites the exact section with its link; when nothing really covers the question
    HIRA says so and offers to send it to HR (a card the person confirms). Leave numbers are added from the
    live leave rules of the person's location, never from the model."""
    from . import retrieval

    hits = retrieval.search(ctx.user, retrieval.expand_query(args["query"]), limit=8)
    hits = [h for h in hits if retrieval.covers(args["query"], h)][:4]
    if not hits:
        return {
            "summary": "The handbook does not cover that. I can send your question to HR: say "
            "'raise it with HR' and I will prepare it for you to confirm.",
            "data": [],
            "covered": False,
        }
    top = hits[0]
    cite = f"{top['title']} ({top['link']})"
    summary = f"From {cite}: {top['text'].split(retrieval.RELATED)[0][:400]}"
    extra = _live_leave_rules(ctx, hits)
    if extra:
        summary += f" Your location's leave rules: {extra}"
    return {
        "summary": summary,
        "data": [
            {"title": h["title"], "text": h["text"].split(retrieval.RELATED)[0], "link": h["link"]}
            for h in hits
        ],
        "cite": [f"{h['title']} ({h['link']})" for h in hits[:2]],
        "covered": True,
    }


def _live_leave_rules(ctx: Ctx, hits: list[dict]) -> str:
    """For a leave-policy hit, the rules engine's own description of the leave types (numbers included)."""
    if not any(h["link"].startswith("/hr/policies#leave") or "Leave policy" in h["title"] for h in hits[:2]):
        return ""
    employee = ctx.employee
    if employee is None:
        return ""
    from hr.assistant import describe_leave_type
    from hr.models import LeaveType

    words = set(re.findall(r"[a-z]+", " ".join(h["text"].lower() for h in hits[:1])))
    types = list(LeaveType.objects.filter(location=employee.location, active=True))
    named = [lt for lt in types if lt.name.lower().split()[0] in words] or types[:3]
    return " ".join(describe_leave_type(lt) for lt in named[:3])[:900]


def find_jobs(ctx: Ctx, args: dict) -> dict:
    from django.db.models import Q

    from jobs.models import Job

    qs = Job.objects.public().select_related("location")
    for word in re.findall(r"[a-z0-9+#.]+", (args.get("keywords") or "").lower())[:4]:
        qs = qs.filter(Q(title__icontains=word) | Q(required_skills__name__icontains=word)).distinct()
    if args.get("location"):
        qs = qs.filter(location__name__icontains=args["location"])
    jobs = list(qs.order_by("-published_at")[:5])
    if not jobs:
        return {"summary": "No open jobs match that right now.", "data": []}
    listing = "; ".join(f"{j.title} ({j.location.name})" for j in jobs)
    return {
        "summary": f"Open jobs: {listing}.",
        "data": [{"title": j.title, "location": j.location.name, "link": f"/jobs/{j.slug}"} for j in jobs],
    }


def my_applications(ctx: Ctx, args: dict) -> dict:
    from applications.models import Application
    from applications.services import CANDIDATE_STATUS_WORDS

    apps = list(
        Application.objects.filter(candidate=ctx.user).select_related("job").order_by("-created_at")[:10]
    )
    if not apps:
        return {"summary": "You have not applied for any job yet.", "data": []}
    rows = [
        {
            "job": a.job.title,
            "status": CANDIDATE_STATUS_WORDS.get(a.status, a.status),
            "next": NEXT_STEPS.get(a.status, ""),
        }
        for a in apps
    ]
    return {
        "summary": "Your applications: "
        + "; ".join(f"{r['job']}: {r['status']}" + (f" ({r['next']})" if r["next"] else "") for r in rows)
        + ".",
        "data": rows,
    }


NEXT_STEPS = {
    "applied": "next: the recruiter reviews it",
    "shortlisted": "next: an assignment or an interview",
    "assignment": "next: take the assignment from the email link",
    "technical": "next: pick an interview time or attend it",
    "selected": "next: the HR round",
    "hr_round": "next: the HR round, then a decision",
    "offer": "next: read and answer your offer",
    "onboarding": "next: upload your joining documents",
}


def leave_balance(ctx: Ctx, args: dict) -> dict:
    from hr import leave

    rows = [r for r in leave.balances(ctx.need_employee()) if not r["unpaid"]]
    text = "; ".join(f"{r['name']}: {_days(r['available'])} available" for r in rows)
    return {"summary": f"Your leave balance: {text}.", "data": rows}


def my_onboarding_checklist(ctx: Ctx, args: dict) -> dict:
    employee = ctx.need_employee()
    tasks = list(employee.tasks.order_by("due_on"))
    if not tasks:
        return {"summary": "You have no onboarding checklist.", "data": []}
    left = [t for t in tasks if not t.done_at]
    done = len(tasks) - len(left)
    nxt = "; ".join(f"{t.title} (due {t.due_on.isoformat()})" for t in left[:3])
    return {
        "summary": f"Onboarding: {done} of {len(tasks)} done." + (f" Next: {nxt}." if left else " All done."),
        "data": [{"title": t.title, "done": bool(t.done_at), "due_on": t.due_on.isoformat()} for t in tasks],
    }


def my_joining_documents(ctx: Ctx, args: dict) -> dict:
    from hr.models import OnboardingDocument

    docs = list(OnboardingDocument.objects.filter(application__candidate=ctx.user).order_by("kind"))
    if not docs:
        return {"summary": "There are no joining documents for you yet.", "data": []}
    rows = [{"document": d.get_kind_display(), "status": d.get_status_display()} for d in docs]
    waiting = [r for r in rows if r["status"] in ("Not uploaded yet", "Re-upload requested")]
    return {
        "summary": f"Joining documents: {len(rows) - len(waiting)} of {len(rows)} handed in."
        + (" Still needed: " + ", ".join(r["document"] for r in waiting) + "." if waiting else ""),
        "data": rows,
    }


def my_payslip(ctx: Ctx, args: dict) -> dict:
    """The person's own finalised payslip: the only tool that returns pay (D-98)."""
    from payroll import services as payroll

    lines = list(payroll.my_payslips(ctx.user))
    if args.get("month"):
        lines = [line for line in lines if line.run.month.strftime("%Y-%m") == args["month"]]
    if not lines:
        return {"summary": "There is no finalised payslip for that month yet.", "data": None}
    line = lines[0]
    data = line.data or {}
    net = data.get("net")
    rupees = f"{(net or 0) / 100:,.2f}" if net is not None else "not set"
    label = payroll.month_label(line.run.month)
    return {
        "summary": (
            f"Your payslip for {label}: net pay Rs {rupees}, {data.get('paid_days', '0')} paid days and "
            f"{data.get('lop_days', '0')} loss-of-pay days."
        ),
        "data": {
            "month": label,
            "net_rupees": rupees,
            "paid_days": data.get("paid_days"),
            "lop_days": data.get("lop_days"),
        },
    }


def team_attendance(ctx: Ctx, args: dict) -> dict:
    from hr import attendance
    from hr.models import Employee

    me = ctx.need_employee()
    reports = list(
        Employee.objects.select_related("department", "user").filter(manager=me, user__is_active=True)
    )
    if not reports:
        return {"summary": "You have no direct reports.", "data": None}
    month = attendance.month_bounds(args.get("month"), _today())
    rows = attendance.team_summary(reports, month)
    totals = {
        key: sum(r.get(key, 0) for r in rows)
        for key in ("present", "late", "missing_checkout", "on_leave", "absent")
    }
    return {
        "summary": (
            f"Your {len(reports)} direct reports in {month.strftime('%B %Y')}: "
            f"{totals['present']} present days, "
            f"{totals['late']} late check-ins, {totals['missing_checkout']} missing check-outs, "
            f"{totals['on_leave']} leave days."
        ),
        "data": totals,
    }


def team_member_leave(ctx: Ctx, args: dict) -> dict:
    """Upcoming leave of one direct report (HR: anyone). Someone else's id is refused."""
    from hr.models import Employee, LeaveRequest, LeaveStatus

    target = Employee.objects.select_related("user", "manager").filter(pk=args["employee_id"]).first()
    allowed = target is not None and (
        ctx.role == "hr" or (ctx.employee is not None and target.manager_id == ctx.employee.id)
    )
    if not allowed:
        raise ToolDenied("You can only look at the leave of your own direct reports.")
    rows = list(
        LeaveRequest.objects.filter(
            employee=target, status__in=(LeaveStatus.PENDING, LeaveStatus.APPROVED), end__gte=_today()
        ).order_by("start")[:5]
    )
    text = "; ".join(
        f"{r.start.isoformat()} to {r.end.isoformat()} ({r.get_status_display().lower()})" for r in rows
    )
    return {
        "summary": f"{target.name}: " + (text + "." if rows else "no upcoming leave."),
        "data": [{"start": r.start.isoformat(), "end": r.end.isoformat(), "status": r.status} for r in rows],
    }


def pipeline_summary(ctx: Ctx, args: dict) -> dict:
    from django.db.models import Count

    from applications.models import Application
    from jobs.services import visible_jobs

    jobs = visible_jobs(ctx.user, with_counts=False).filter(status="open")
    counts = dict(
        Application.objects.filter(job__in=jobs)
        .values_list("status")
        .annotate(n=Count("id"))
        .values_list("status", "n")
    )
    order = (
        "applied",
        "shortlisted",
        "assignment",
        "technical",
        "selected",
        "hr_round",
        "offer",
        "onboarding",
    )
    text = ", ".join(f"{s.replace('_', ' ')} {counts.get(s, 0)}" for s in order)
    return {
        "summary": f"Across your {jobs.count()} open jobs: {text}.",
        "data": {s: counts.get(s, 0) for s in order},
    }


def ai_usage_summary(ctx: Ctx, args: dict) -> dict:
    from django.db.models import Count

    from .control import month_spend
    from .models import AICall

    since = timezone.now() - timedelta(hours=24)
    by_outcome = dict(
        AICall.objects.filter(created_at__gte=since).values_list("outcome").annotate(n=Count("id"))
    )
    total = sum(by_outcome.values())
    spend = month_spend()
    return {
        "summary": (
            f"In the last 24 hours HIRA handled {total} turns; estimated spend this month Rs {spend:.2f}."
        ),
        "data": {"last_24h": by_outcome, "month_spend_inr": str(spend)},
    }


# ---------------------------------------------------------------- write tools (proposals)
def prepare_leave(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from hr import leave
    from hr.models import LeaveType

    employee = ctx.need_employee()
    if not args.get("start"):  # Prompt 10: dates in words ("next Friday", "kal"); the engine still decides
        from .tools_people import _dates_from

        start, end = _dates_from(args.get("when") or ctx.message, _today())
        if start is None:
            raise ToolInvalid("Which day? For example: next Friday, 12 Dec, or 2026-12-18.")
        args = {**args, "start": start.isoformat(), "end": args.get("end") or (end or start).isoformat()}
        if not args.get("half") and re.search(r"\bhalf\b", ctx.message or "", re.I):
            args["half"] = "first"
    if not args.get("leave_type"):
        from .tools_people import _leave_type_from

        args = {**args, "leave_type": _leave_type_from(args.get("when") or ctx.message) or "casual"}
    data = {
        "leave_type": args["leave_type"],
        "start": args["start"],
        "end": args.get("end") or args["start"],
        "half": args.get("half", ""),
        "reason": args.get("reason", ""),
    }
    result = leave.check(employee, data)
    if result.errors:
        raise ToolInvalid(" ".join(str(v) for v in result.errors.values()))
    lt = LeaveType.objects.filter(location=employee.location, code=data["leave_type"]).first()
    span = data["start"] if data["start"] == data["end"] else f"{data['start']} to {data['end']}"
    summary = (
        f"Apply {lt.name.lower() if lt else data['leave_type']} on {span} ({leave.fmt_days(result.days)})?"
    )
    if result.warnings:
        summary += " Note: " + result.warnings[0]
    return summary[:300], data


def execute_leave(user, args: dict, request=None) -> dict:
    from hr import leave
    from hr.models import Employee

    employee = Employee.objects.filter(user=user).first()
    if employee is None:
        raise ToolDenied("You have no employee record.")
    request_obj = leave.apply(employee, user, args, request=request)
    return {
        "summary": f"Sent for approval: {leave.fmt_days(request_obj.days)}.",
        "leave_id": str(request_obj.id),
    }


def _visible_application(user, application_id):
    from applications.models import Application
    from jobs.services import visible_jobs

    app = Application.objects.select_related("job").filter(pk=application_id).first()
    if app is None or not visible_jobs(user, with_counts=False).filter(pk=app.job_id).exists():
        raise ToolDenied("That application is not in your jobs.")
    return app


STAGES = ["shortlisted", "assignment", "technical", "selected", "hr_round", "offer", "rejected"]


def prepare_stage_move(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from rest_framework.exceptions import PermissionDenied, ValidationError

    from applications import pipeline
    from applications.models import ApplicationStatus

    app = _visible_application(ctx.user, args["application_id"])
    new = args["to_status"]
    if new == "rejected" and not args.get("rejection_reason"):
        raise ToolInvalid("Rejecting needs a reason.")
    try:
        pipeline.authorize(ctx.user, app, new)
        pipeline.check_order(app, new)
    except (PermissionDenied, ValidationError) as exc:
        raise ToolDenied(str(getattr(exc, "detail", exc))[:200]) from None
    old_label = ApplicationStatus(app.status).label
    new_label = ApplicationStatus(new).label
    summary = f"Move the {app.job.title} application {str(app.id)[:8]} from {old_label} to {new_label}?"
    return summary[:300], {
        "application_id": str(app.id),
        "to_status": new,
        "reason": args.get("rejection_reason", ""),
    }


def execute_stage_move(user, args: dict, request=None) -> dict:
    from applications.models import ApplicationStatus
    from applications.services import move_application

    app = _visible_application(user, args["application_id"])
    move_application(app, args["to_status"], user, reason=args.get("reason", ""), request=request)
    return {"summary": f"Moved to {ApplicationStatus(args['to_status']).label}."}


TOOLS: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    TOOLS[tool.name] = tool
    return tool


ALL = ("hiring", "onboarding", "employee", "performance", "payroll", "admin", "hr")

register(
    Tool(
        "search_knowledge",
        "Search the handbook, policies, FAQs, jobs and learning resources the person may read. "
        "Use for: policy, rule, handbook, faq, sandwich, notice, holiday, process, escalation, culture, "
        "company, carry forward, work from home, wfh, hybrid, dress code, conduct, gift, expense, expenses, "
        "reimbursement, claim, travel, harassment, posh, grievance, complaint, laptop, password, security, "
        "probation, notice period, resign, maternity, paternity, parental, sick note, medical certificate, "
        "working hours, shift, late, regularisation rule, payroll cut-off, salary date, pay date, "
        "bank change, kab milti, kitne din.",
        obj({"query": {"type": "string", "maxLength": 200}}, ["query"]),
        "ai.chat",
        ALL,
        handler=search_knowledge,
    )
)
register(
    Tool(
        "find_jobs",
        "Open jobs on the career site. Use for: jobs, openings, vacancies, roles, positions.",
        obj(
            {"keywords": {"type": "string", "maxLength": 80}, "location": {"type": "string", "maxLength": 60}}
        ),
        "careers.list",
        ("hiring",),
        handler=find_jobs,
    )
)
register(
    Tool(
        "my_applications",
        "The candidate's own applications, their stage and the next step. Use for: my "
        "application, my applications, application status, applied jobs, applied.",
        obj({}),
        "applications.list_mine",
        ("hiring", "onboarding"),
        handler=my_applications,
    )
)
register(
    Tool(
        "leave_balance",
        "The person's own leave balances. Use for: leave balance, leaves left, leave left, how many leaves, "
        "how many leave, chutti, kitni leave, balance.",
        obj({}),
        "leave.read",
        ("employee", "onboarding"),
        handler=leave_balance,
    )
)
register(
    Tool(
        "propose_leave",
        "Prepare a leave request for the person to confirm (never submits on its own); dates may be words "
        "such as next Friday. Use for: apply leave, take leave, book leave, request leave, leave on, "
        "chutti chahiye, leave chahiye.",
        obj(
            {
                "leave_type": {"type": "string", "enum": ["casual", "sick", "earned", "comp_off", "lop"]},
                "start": DATE,
                "end": DATE,
                "half": {"type": "string", "enum": ["", "first", "second"]},
                "reason": {"type": "string", "maxLength": 300},
                "when": {"type": "string", "maxLength": 200},
            },
        ),
        "leave.apply",
        ("employee",),
        kind="write",
        prepare=prepare_leave,
        execute=execute_leave,
        approval="The request then goes to the reporting manager (and HR above the location's threshold).",
        intent=r"\b(leaves?|off|holidays?|vacation|chutti|sick|absent|break|wfh)\b",
    )
)
register(
    Tool(
        "my_onboarding_checklist",
        "The new employee's onboarding checklist. Use for: onboarding, checklist, first week, tasks left.",
        obj({}),
        "onboarding.mine",
        ("onboarding", "employee"),
        handler=my_onboarding_checklist,
    )
)
register(
    Tool(
        "my_joining_documents",
        "The joining documents of a candidate who accepted an offer. Use for: "
        "joining documents, documents, upload.",
        obj({}),
        "onboarding.documents",
        ("onboarding",),
        handler=my_joining_documents,
    )
)
register(
    Tool(
        "my_payslip",
        "Explain the person's own finalised payslip. Use for: payslip, salary, pay, net pay, deductions.",
        obj({"month": {"type": "string", "format": "month", "maxLength": 7}}),
        "payroll.payslips",
        ("payroll",),
        pay=True,
        handler=my_payslip,
    )
)
register(
    Tool(
        "team_attendance",
        "Attendance totals for the manager's direct reports this month. Use "
        "for: team attendance, late, attendance.",
        obj({"month": {"type": "string", "format": "month", "maxLength": 7}}),
        "attendance.team",
        ("performance",),
        handler=team_attendance,
    )
)
register(
    Tool(
        "team_member_leave",
        "Upcoming leave of one direct report. Use for: report leave, team member leave.",
        obj({"employee_id": UUID}, ["employee_id"]),
        "team.calendar",
        ("performance",),
        handler=team_member_leave,
    )
)
register(
    Tool(
        "pipeline_summary",
        "How many applications sit at each stage across the jobs the person can see. "
        "Use for: pipeline, candidates, hiring status, funnel.",
        obj({}),
        "jobs.applications",
        ("hiring", "performance"),
        handler=pipeline_summary,
    )
)
register(
    Tool(
        "propose_stage_move",
        "Prepare moving one application to another pipeline stage, for the recruiter or HR to confirm. "
        "Use for: move candidate, shortlist, reject, next stage.",
        obj(
            {
                "application_id": UUID,
                "to_status": {"type": "string", "enum": STAGES},
                "rejection_reason": {
                    "type": "string",
                    "enum": [
                        "skills_gap",
                        "experience_gap",
                        "stronger_fit",
                        "role_filled",
                        "interview_outcome",
                        "no_response",
                        "other",
                    ],
                },
            },
            ["application_id", "to_status"],
        ),
        "applications.status",
        ("hiring",),
        kind="write",
        prepare=prepare_stage_move,
        execute=execute_stage_move,
        approval=(
            "The pipeline's own rules apply: who controls the stage, "
            "preconditions, and HR from the HR round on."
        ),
        intent=r"\b(move|shortlist\w*|reject\w*|advance|progress|stage|forward|assignment|technical|select\w*|offer|hr round)\b",  # noqa: E501
    )
)
register(
    Tool(
        "ai_usage_summary",
        "HIRA's AI usage and estimated spending (admin). Use for: usage, spend, cost, ai calls.",
        obj({}),
        "ai.usage",
        ("admin",),
        handler=ai_usage_summary,
    )
)


def tools_for(user, agent: str) -> list[Tool]:
    """The tools the model is offered: the agent's tools that the person's role may use."""
    return [t for t in TOOLS.values() if agent in t.agents and t.allows(user)]


def run(ctx: Ctx, name: str, args, offered: list[str]) -> tuple[str, dict]:
    """Run one tool call. Returns (outcome, payload). Never raises for the model's mistakes."""
    from .models import ToolOutcome as O

    started = time.monotonic()
    tool = TOOLS.get(name)
    if tool is None or name not in offered:
        return O.NOT_OFFERED, {"error": "That tool is not available to you."}
    if not tool.allows(ctx.user):
        return O.DENIED, {"error": "Your role may not do that."}
    try:
        if tool.kind == "write" and tool.intent and not re.search(tool.intent, ctx.message or "", re.I):
            return O.DENIED, {"error": "You did not ask for that change, so I did not prepare it."}
        clean_args = validate(tool.parameters, args)
        if tool.kind == "write":
            summary, stored = tool.prepare(ctx, clean_args)
            proposal = create_proposal(ctx.user, tool.name, stored, summary)
            return O.PROPOSAL, {
                "summary": f"I prepared this for you to confirm: {summary}",
                "proposal": proposal_dict(proposal),
            }
        result = tool.handler(ctx, clean_args)
        return O.OK, result
    except ToolDenied as exc:
        return O.DENIED, {"error": str(exc)}
    except ToolInvalid as exc:
        return O.INVALID, {"error": str(exc)}
    except Exception:  # noqa: BLE001 - a broken tool must never break the turn
        return O.ERROR, {"error": "That did not work. Please use the normal screen for it."}
    finally:
        ctx_latency = int((time.monotonic() - started) * 1000)
        ctx.last_latency = ctx_latency  # type: ignore[attr-defined]


# ---------------------------------------------------------------- proposals
PROPOSAL_MINUTES = 30


def create_proposal(user, tool: str, args: dict, summary: str):
    import json

    from .models import AIProposal

    return AIProposal.objects.create(
        user=user,
        tool=tool,
        args=json.dumps(args),
        summary=summary,
        expires_at=timezone.now() + timedelta(minutes=PROPOSAL_MINUTES),
    )


def proposal_dict(p) -> dict:
    tool = TOOLS.get(p.tool)
    return {
        "id": str(p.id),
        "tool": p.tool,
        "summary": p.summary,
        "status": p.status,
        "approval": tool.approval if tool else "",
        "expires_at": p.expires_at.isoformat(),
        "result": p.result,
    }


def confirm(proposal, user, request=None) -> dict:
    """The person pressed Confirm. Permissions are checked again now, with the normal service."""
    import json

    from rest_framework.exceptions import APIException, ValidationError

    from core.audit import audit

    from .models import ProposalStatus as P

    if proposal.status != P.PENDING:
        raise ValidationError({"detail": "This card was already used."})
    if proposal.expires_at <= timezone.now():
        proposal.status = P.EXPIRED
        proposal.save(update_fields=["status"])
        raise ValidationError({"detail": "This card expired. Ask HIRA again."})
    tool = TOOLS.get(proposal.tool)
    if tool is None or not tool.allows(user):
        raise ValidationError({"detail": "Your role may not do that."})
    try:
        result = tool.execute(user, json.loads(proposal.args or "{}"), request)
    except ToolDenied as exc:
        result, proposal.status = {"summary": str(exc)}, P.FAILED
    except (ValidationError, APIException) as exc:
        result, proposal.status = {"summary": _detail(exc)}, P.FAILED
    else:
        proposal.status = P.DONE
    proposal.result, proposal.decided_at = result, timezone.now()
    proposal.save(update_fields=["status", "result", "decided_at"])
    audit(
        request,
        "ai.proposal_confirmed",
        actor=user,
        target=proposal,
        tool=proposal.tool,
        status=proposal.status,
    )
    return proposal_dict(proposal)


def cancel(proposal, user, request=None) -> dict:
    from core.audit import audit

    from .models import ProposalStatus as P

    if proposal.status == P.PENDING:
        proposal.status, proposal.decided_at = P.CANCELLED, timezone.now()
        proposal.save(update_fields=["status", "decided_at"])
        audit(request, "ai.proposal_cancelled", actor=user, target=proposal, tool=proposal.tool)
    return proposal_dict(proposal)


def _detail(exc) -> str:
    detail = getattr(exc, "detail", str(exc))
    if isinstance(detail, dict):
        return " ".join(str(v[0] if isinstance(v, list) else v) for v in detail.values())[:300]
    if isinstance(detail, list):
        return " ".join(str(v) for v in detail)[:300]
    return str(detail)[:300]


# Registering the Prompt 9 (hiring) and Prompt 10 (HR, joiners, employees) tools.
from . import tools_hiring, tools_insights, tools_people  # noqa: E402,F401
