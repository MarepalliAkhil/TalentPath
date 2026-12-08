# ruff: noqa: E501  (tool descriptions are the model-facing text; kept on one line each)
"""Prompt 10 tools: HIRA for HR, new joiners and employees.

- HR (agent "hr", HR-only policy actions): onboarding tracker, compliance flags, the document checker and
  offer letter drafts. The tracker, flags and checker are rules (hr.compliance), not AI; a document's file,
  ID number and the typed name never leave the server in a tool result.
- New joiners (agent "onboarding"): what to upload and how, buddy, manager and the first-week plan.
- Employees (agents "employee" and "payroll", own data only): leave via a proposal card checked by the
  leave engine, cancel a future leave, an attendance correction for the manager, payslips, why pay changed
  (figures from the payroll records, through the number checker), learning links, holidays and people.

Every write is a proposal card; the person confirms, then the normal service runs with its normal rules.
"""

import re
from datetime import date, timedelta

from .tools import DATE, Ctx, Tool, ToolDenied, ToolInvalid, _today, obj, register

PERSON = {"type": "string", "maxLength": 120}
WHEN = {"type": "string", "maxLength": 200}


# ---------------------------------------------------------------- helpers
def _dates_from(text: str, today: date) -> tuple[date | None, date | None]:
    """Dates from plain words, typos and Hinglish included (the same parser as the HR assistant)."""
    from hr import assistant

    _, tokens = assistant.normalise(text or "")
    return assistant.parse_dates(tokens, today)


def _leave_type_from(text: str) -> str | None:
    from hr import assistant

    _, tokens = assistant.normalise(text or "")
    return next((assistant.TYPE_WORDS[t] for t in tokens if t in assistant.TYPE_WORDS), None)


def _onboarding_app(ctx: Ctx, person: str):
    """One joiner at Onboarding (or with an offer) that HR named: by name words or the 4-character code."""
    from applications.models import Application
    from applications.models import ApplicationStatus as S

    text = (person or "").strip().lower()
    qs = Application.objects.filter(status__in=[S.ONBOARDING, S.OFFER, S.HR_ROUND, S.HIRED]).select_related(
        "candidate", "job"
    )
    code = re.search(r"\b([0-9a-f]{4})\b", text)
    words = [w for w in re.findall(r"[a-z]+", text) if len(w) > 2]
    matches = []
    for app in qs:
        name = (app.candidate.full_name or "").lower()
        if code and app.id.hex.startswith(code.group(1)):
            matches.append(app)
        elif words and any(w in name.split() for w in words):
            matches.append(app)
    onboarding = [a for a in matches if a.status == S.ONBOARDING]
    if len(onboarding) == 1:
        return onboarding[0]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ToolInvalid("I could not find that joiner. Give their name as on the HR pipeline.")
    raise ToolInvalid("More than one joiner matches. Give the full name.")


# ---------------------------------------------------------------- HR
def onboarding_tracker(ctx: Ctx, args: dict) -> dict:
    from hr import compliance

    rows = compliance.onboarding_tracker(_today())
    if not rows:
        return {
            "summary": "Nobody is stuck in onboarding: no pending documents or overdue tasks.",
            "data": [],
        }
    parts = []
    for r in rows[:8]:
        bits = []
        if r["pending"]:
            bits.append("not uploaded: " + ", ".join(r["pending"]))
        if r["reupload"]:
            bits.append("re-upload requested: " + ", ".join(r["reupload"]))
        if r["waiting_for_hr"]:
            bits.append("waiting for your review: " + ", ".join(r["waiting_for_hr"]))
        if r["after_joining"]:
            bits.append(
                "after joining: "
                + ", ".join(f"{a['document']} (due {a['due_on'] or 'no date'})" for a in r["after_joining"])
            )
        if r["overdue_tasks"]:
            bits.append(
                "overdue tasks: "
                + ", ".join(f"{t['task']} (due {t['due_on']})" for t in r["overdue_tasks"][:3])
            )
        parts.append(f"{r['name']} ({r['link']}): " + "; ".join(bits))
    return {"summary": f"{len(rows)} joiner(s) need something. " + " | ".join(parts), "data": rows}


def compliance_flags(ctx: Ctx, args: dict) -> dict:
    from hr import compliance

    flags = compliance.compliance_flags(_today())
    if not flags:
        return {"summary": "No compliance flags today.", "data": []}
    counts = {k: sum(1 for f in flags if f["code"] == k) for k in compliance.FLAG_LABELS}
    head = "; ".join(f"{compliance.FLAG_LABELS[k]}: {n}" for k, n in counts.items() if n)
    detail = " | ".join(f"{f['person']}: {f['message']} ({f['link']})" for f in flags[:8])
    return {"summary": f"Compliance flags. {head}. {detail}", "data": flags, "link": "/hr/compliance"}


def check_joiner_documents(ctx: Ctx, args: dict) -> dict:
    """The rule-based document checker. Only labels, statuses, dates and flag text go back: never a file,
    an ID number or the name typed on a form (identity documents are never sent to an AI provider)."""
    from hr import compliance

    app = _onboarding_app(ctx, args["person"])
    flags = compliance.check_documents(app, _today())
    safe = [{"document": f["label"], "code": f["code"], "message": f["message"]} for f in flags]
    link = f"/hr/pipeline/{app.id}"
    if not safe:
        return {
            "summary": f"No problems found in {app.candidate.full_name}'s documents ({link}).",
            "data": [],
        }
    return {
        "summary": f"{app.candidate.full_name}'s documents ({link}): " + " ".join(f["message"] for f in safe),
        "data": safe,
    }


def draft_offer_letter(ctx: Ctx, args: dict) -> dict:
    from offers.drafting import draft_letter_text
    from offers.models import OfferStatus

    app = _onboarding_app(ctx, args["person"])
    offer = (
        app.offers.filter(status__in=[OfferStatus.DRAFT, OfferStatus.REJECTED])
        .order_by("-created_at")
        .first()
    )
    if offer is None:
        raise ToolInvalid(
            "There is no draft offer for that candidate. Create the offer first; I draft only the welcome "
            "paragraph and role summary."
        )
    out = draft_letter_text(offer, ctx.user)
    link = f"/offers/{offer.id}"
    return {
        "summary": (
            f"Draft for the offer letter ({link}). Welcome: {out['welcome_paragraph']} Role summary: "
            f"{out['role_summary']} Review and save it on the offer, then submit it for approval as usual. "
            "Pay, terms and the legal text come from the offer record and the fixed template."
        ),
        "data": {"offer": link, **out},
    }


def open_hr_tickets(ctx: Ctx, args: dict) -> dict:
    from hr.models import HRTicket, TicketStatus

    rows = list(HRTicket.objects.filter(status=TicketStatus.OPEN).select_related("user")[:20])
    if not rows:
        return {"summary": "No open questions for HR.", "data": []}
    return {
        "summary": f"{len(rows)} open question(s) for HR (/hr/tickets): "
        + "; ".join(f"{t.user.full_name}: {t.subject}" for t in rows[:6]),
        "data": [{"from": t.user.full_name, "subject": t.subject} for t in rows],
    }


# ---------------------------------------------------------------- questions for HR (any signed-in person)
def prepare_ticket(ctx: Ctx, args: dict) -> tuple[str, dict]:
    question = " ".join((args.get("question") or "").split())
    question = re.sub(r"^(yes|ok|okay|please|haan|ha)[,.!\s]+", "", question, flags=re.I)
    question = (
        re.sub(r"^(raise|create|open|send)\b.*?\b(hr|ticket)\b[:,.\s-]*", "", question, flags=re.I)
        or question
    )
    if len(question) < 10:
        raise ToolInvalid("Tell me the question for HR in a sentence, and I will prepare it.")
    return f'Send this question to HR? "{question[:200]}"', {"question": question[:2000]}


def execute_ticket(user, args: dict, request=None) -> dict:
    from hr import tickets

    ticket = tickets.raise_ticket(user, args["question"], request=request)
    return {
        "summary": "Sent to HR. You will get a notification when they answer.",
        "ticket_id": str(ticket.id),
    }


# ---------------------------------------------------------------- new joiners
def joining_overview(ctx: Ctx, args: dict) -> dict:
    """For a candidate who accepted an offer: what to upload, how, and what happens next."""
    from applications.models import Application
    from applications.models import ApplicationStatus as S
    from hr import documents

    apps = list(
        Application.objects.filter(candidate=ctx.user, status__in=[S.ONBOARDING, S.HIRED]).select_related(
            "job"
        )
    )
    if not apps:
        return {"summary": "You have no accepted offer with joining steps yet.", "data": None}
    app = apps[0]
    offer = documents.accepted_offer(app)
    terms = offer.data if offer else {}
    docs = list(app.documents.all())
    need = [d.get_kind_display() for d in docs if d.status in ("pending", "reupload")]
    later = [
        f"{d.get_kind_display()} (due {d.due_on.isoformat()})"
        for d in docs
        if d.status == "excused" and d.due_on
    ]
    parts = [f"Welcome! Your joining checklist for {app.job.title}."]
    if terms.get("joining_date"):
        parts.append(f"Joining date: {terms['joining_date']}.")
    if terms.get("reporting_manager_name"):
        parts.append(f"Reporting manager: {terms['reporting_manager_name']}.")
    if need:
        parts.append("Still to upload: " + ", ".join(need) + ".")
    else:
        parts.append("All your documents are handed in; HR reviews them.")
    parts.append(
        "Documents are uploaded on Joining documents (/candidate/onboarding) as a PDF, JPG or PNG up to 5 MB "
        "each; bank details are a short form, not a file. HR may ask for a re-upload with a reason."
    )
    if later:
        parts.append("Agreed for after joining: " + ", ".join(later) + ".")
    parts.append(
        "When every document is approved, HR completes onboarding: you get your employee account, buddy, "
        "first-week plan and checklist on the Welcome page."
    )
    return {
        "summary": " ".join(parts),
        "data": {
            "job": app.job.title,
            "joining_date": terms.get("joining_date"),
            "still_needed": need,
            "after_joining": later,
        },
    }


def welcome_overview(ctx: Ctx, args: dict) -> dict:
    """For an employee in onboarding (or anyone asking): buddy, manager, first-week plan and checklist."""
    employee = ctx.need_employee()
    parts = []
    if employee.manager_id:
        parts.append(f"Your reporting manager is {employee.manager.user.full_name}.")
    buddy = employee.buddy
    parts.append(f"Your buddy is {buddy.user.full_name}." if buddy else "HR has not assigned a buddy yet.")
    sessions = list(employee.sessions.order_by("day", "starts")[:6])
    if sessions:
        parts.append(
            "First week: "
            + "; ".join(f"{s.day.isoformat()} {s.starts:%H:%M} {s.title}" for s in sessions)
            + "."
        )
    tasks = list(employee.tasks.order_by("due_on"))
    left = [t for t in tasks if not t.done_at]
    if tasks:
        parts.append(f"Checklist: {len(tasks) - len(left)} of {len(tasks)} done.")
        if left:
            parts.append(
                "Next: " + "; ".join(f"{t.title} (due {t.due_on.isoformat()})" for t in left[:3]) + "."
            )
    parts.append("Everything is on your Welcome page (/welcome).")
    return {
        "summary": " ".join(parts),
        "data": {
            "manager": employee.manager.user.full_name if employee.manager_id else None,
            "buddy": buddy.user.full_name if buddy else None,
            "sessions": [{"day": s.day.isoformat(), "title": s.title} for s in sessions],
            "tasks_left": len(left),
        },
    }


# ---------------------------------------------------------------- employees: leave and attendance
def prepare_cancel_leave(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from hr import leave
    from hr.models import LeaveRequest, LeaveStatus

    employee = ctx.need_employee()
    today = _today()
    day = None
    if args.get("date"):
        day = date.fromisoformat(args["date"])
    else:
        day, _ = _dates_from(args.get("when") or ctx.message, today)
    qs = LeaveRequest.objects.filter(
        employee=employee, status__in=[LeaveStatus.PENDING, LeaveStatus.APPROVED], start__gt=today
    ).select_related("leave_type")
    if day is not None:
        qs = qs.filter(start__lte=day, end__gte=day)
    found = list(qs.order_by("start")[:2])
    if not found:
        raise ToolInvalid(
            "I found no future leave of yours on that day to cancel. Leave can be cancelled before it starts."
        )
    if len(found) > 1:
        raise ToolInvalid("You have more than one future leave. Tell me the date of the one to cancel.")
    req = found[0]
    span = (
        req.start.isoformat() if req.start == req.end else f"{req.start.isoformat()} to {req.end.isoformat()}"
    )
    state = "approved" if req.status == LeaveStatus.APPROVED else "waiting for approval"
    summary = f"Cancel your {req.leave_type.name.lower()} on {span} ({leave.fmt_days(req.days)}, {state})?"
    if req.status == LeaveStatus.APPROVED and not req.leave_type.unpaid:
        summary += " The days go back to your balance."
    return summary[:300], {"leave_id": str(req.id)}


def execute_cancel_leave(user, args: dict, request=None) -> dict:
    from hr import leave
    from hr.models import LeaveRequest

    req = LeaveRequest.objects.filter(pk=args["leave_id"], employee__user=user).first()
    if req is None:
        raise ToolDenied("That leave is not yours.")
    leave.cancel(req, user, request=request)
    return {"summary": "Cancelled. Your manager was told."}


def prepare_regularisation(ctx: Ctx, args: dict) -> tuple[str, dict]:
    from hr.calendar_rules import policy_for
    from hr.models import AttendanceRecord

    employee = ctx.need_employee()
    today = _today()
    if args.get("date"):
        day = date.fromisoformat(args["date"])
    else:
        day, _ = _dates_from(args.get("when") or ctx.message, today)
        if day is None and re.search(r"\b(yesterday|kal)\b", (ctx.message or "").lower()):
            day = today - timedelta(days=1)
        if (
            day is not None
            and day >= today
            and re.search(r"\b(kal|yesterday)\b", (ctx.message or "").lower())
        ):
            day = today - timedelta(days=1)  # "kal" in a past-tense sentence is yesterday
        if day is None:
            day = today - timedelta(days=1)
    policy = policy_for(employee.location)
    record = AttendanceRecord.objects.filter(employee=employee, date=day).first()
    check_in = args.get("check_in") or (
        record.check_in.astimezone(_ist()).strftime("%H:%M")
        if record and record.check_in
        else policy.shift_start.strftime("%H:%M")
    )
    check_out = args.get("check_out") or policy.shift_end.strftime("%H:%M")
    reason = (args.get("reason") or "").strip() or "Forgot to check out; correcting the day."
    data = {
        "date": day.isoformat(),
        "check_in": check_in,
        "check_out": check_out,
        "mode": args.get("mode") or (record.mode if record else "office"),
        "reason": reason[:300],
    }
    # Same checks as the service, without saving anything (the proposal is only a card until confirmed).
    if day >= today:
        raise ToolInvalid("Regularise a past day; use check-in and check-out for today.")
    if day < today - timedelta(days=30):
        raise ToolInvalid("Regularisation is open for the last 30 days.")
    if check_out <= check_in:
        raise ToolInvalid("Check-out must be after check-in.")
    from hr.calendar_rules import DayBook

    if not DayBook(employee.location, day, day).is_working(day):
        raise ToolInvalid(f"{day.isoformat()} is a weekly off or a holiday, so there is nothing to correct.")
    summary = (
        f"Send an attendance correction to your manager for {day.isoformat()}: {check_in} to {check_out}? "
        "Your manager approves or rejects it."
    )
    return summary, data


def _ist():
    import zoneinfo

    return zoneinfo.ZoneInfo("Asia/Kolkata")


def execute_regularisation(user, args: dict, request=None) -> dict:
    from hr import attendance
    from hr.models import Employee

    employee = Employee.objects.select_related("location").filter(user=user).first()
    if employee is None:
        raise ToolDenied("You have no employee record.")
    reg = attendance.request_regularisation(employee, args, request=request)
    who = reg.approver.full_name if reg.approver else "your manager"
    return {"summary": f"Sent to {who} for approval.", "regularisation_id": str(reg.id)}


# ---------------------------------------------------------------- employees: pay
def _line_figures(line) -> dict:
    data = line.data or {}
    approved = [c for c in line.corrections.all() if c.status == "approved"]
    net = data.get("net")
    total = (net or 0) + sum(c.amount_paise for c in approved) if net is not None else None
    return {
        "month": line.run.month.strftime("%Y-%m"),
        "monthly": data.get("monthly"),
        "lop": data.get("lop") or 0,
        "lop_days": data.get("lop_days", "0"),
        "unpaid_leave_days": data.get("unpaid_leave_days", "0"),
        "absent_days": data.get("absent_days", "0"),
        "paid_leave_days": data.get("paid_leave_days", "0"),
        "overtime": data.get("overtime") or 0,
        "overtime_minutes": data.get("approved_overtime_minutes") or 0,
        "adjustment": data.get("adjustment") or 0,
        "adjustment_reason": line.adjustment_reason,
        "bonus": data.get("bonus") or 0,
        "bonus_rule": data.get("bonus_rule") or {},
        "corrections": [(c.amount_paise, c.reason) for c in approved],
        "net": net,
        "net_final": total,
    }


def list_payslips(ctx: Ctx, args: dict) -> dict:
    from payroll import rules
    from payroll import services as payroll

    lines = list(payroll.my_payslips(ctx.user)[:12])
    if not lines:
        return {"summary": "You have no finalised payslips yet.", "data": []}
    rows = []
    for line in lines:
        f = _line_figures(line)
        rows.append(
            {
                "month": payroll.month_label(line.run.month),
                "net": rules.rupees_text(f["net_final"]) if f["net_final"] is not None else "not set",
                "link": f"/payroll/payslips/{line.id}",
            }
        )
    return {
        "summary": "Your payslips: " + "; ".join(f"{r['month']}: {r['net']} ({r['link']})" for r in rows[:6]),
        "data": rows,
    }


def explain_pay_change(ctx: Ctx, args: dict) -> dict:
    """Why this month's pay differs from last month's: each line from the payroll records, never computed
    by the model. Rupee figures are the engine's stored values formatted by payroll.rules."""
    from payroll import rules
    from payroll import services as payroll

    lines = list(payroll.my_payslips(ctx.user)[:13])
    if args.get("month"):
        idx = next((i for i, ln in enumerate(lines) if ln.run.month.strftime("%Y-%m") == args["month"]), None)
        if idx is None:
            return {"summary": "There is no finalised payslip for that month.", "data": None}
        lines = lines[idx:]
    if not lines:
        return {"summary": "You have no finalised payslip yet, so there is nothing to compare.", "data": None}
    now = _line_figures(lines[0])
    t = rules.rupees_text
    label = payroll.month_label(lines[0].run.month)
    link = f"/payroll/payslips/{lines[0].id}"
    if now["net"] is None:
        return {"summary": f"Your {label} payslip has no pay set yet. Ask HR.", "data": None}
    parts = [f"{label} ({link}): monthly pay {t(now['monthly'])}."]
    if now["lop"]:
        parts.append(
            f"Loss of pay {t(-now['lop'])} for {now['lop_days']} day(s) "
            f"({now['unpaid_leave_days']} unpaid leave, {now['absent_days']} absent)."
        )
    else:
        parts.append("No loss-of-pay days.")
    if now["paid_leave_days"] not in ("0", 0, None):
        parts.append(f"{now['paid_leave_days']} day(s) of paid leave (no deduction).")
    if now["overtime"]:
        parts.append(f"Overtime {t(now['overtime'])} for {now['overtime_minutes']} approved minutes.")
    if now["adjustment"]:
        reason = now["adjustment_reason"] or "no reason recorded"
        parts.append(f"Adjustment {t(now['adjustment'])}: {reason}.")
    rule = now["bonus_rule"]
    if now["bonus"]:
        parts.append(
            f"Performance bonus {t(now['bonus'])}: rating {rule.get('rating')} in {rule.get('cycle')}, "
            f"{rule.get('percent')} % of the monthly pay"
            + (", capped" if rule.get("capped") else "")
            + f"; loss-of-pay days in the cycle {rule.get('lop_days_in_cycle')} (limit {rule.get('max_lop_days')})."
        )
    elif rule:
        parts.append(f"No performance bonus this month: {rule.get('reason', 'the condition was not met')}")
    for amount, reason in now["corrections"]:
        parts.append(f"Correction {t(amount)}: {reason}.")
    parts.append(f"Net pay {t(now['net_final'])}.")
    data = {"month": label, "net": t(now["net_final"]), "link": link}
    if len(lines) > 1:
        before = _line_figures(lines[1])
        if before["net_final"] is not None:
            before_label = payroll.month_label(lines[1].run.month)
            diff = now["net_final"] - before["net_final"]
            if diff == 0:
                parts.append(f"Same as {before_label} ({t(before['net_final'])}).")
            else:
                word = "lower" if diff < 0 else "higher"
                parts.append(f"That is {t(abs(diff))} {word} than {before_label} ({t(before['net_final'])}).")
                causes = []
                for key, name in (
                    ("monthly", "monthly pay"),
                    ("lop", "loss of pay"),
                    ("overtime", "overtime"),
                    ("adjustment", "adjustment"),
                    ("bonus", "performance bonus"),
                ):
                    a, b = now[key] or 0, before[key] or 0
                    if a != b:
                        causes.append(f"{name} {t(b)} -> {t(a)}")
                corr_now = sum(a for a, _ in now["corrections"])
                corr_before = sum(a for a, _ in before["corrections"])
                if corr_now != corr_before:
                    causes.append(f"corrections {t(corr_before)} -> {t(corr_now)}")
                if causes:
                    parts.append("What changed: " + "; ".join(causes) + ".")
            data["previous"] = {"month": before_label, "net": t(before["net_final"])}
    return {"summary": " ".join(parts), "data": data}


# ---------------------------------------------------------------- employees: growth, holidays, people
def learning_suggestions(ctx: Ctx, args: dict) -> dict:
    from growth import graph
    from growth.services import next_role

    ctx.need_employee()
    result = next_role(ctx.user)
    levels = result.get("levels") or []
    if not levels:
        return {
            "summary": "There is no next level mapped for your role yet, so I have no learning suggestions. "
            "Your Career page (/career) shows jobs you are close to.",
            "data": [],
        }
    level = levels[0]
    picks = []
    for step in level["path"]:
        link = graph.link_for(step["slug"])  # curated links only (https, from the learning links file)
        if link:
            picks.append({"skill": step["name"], "title": link["title"], "url": link["url"]})
        if len(picks) == 4:
            break
    missing = ", ".join(m["name"] for m in level["missing"][:5]) or "none"
    if not picks:
        return {
            "summary": f"Next level: {level['level']} ({', '.join(level['titles'][:2])}). Skills to add: {missing}. "
            "No curated learning links for these yet.",
            "data": [],
        }
    return {
        "summary": f"Next level: {level['level']} ({', '.join(level['titles'][:2])}). Skills to add: {missing}. "
        "Start with: " + "; ".join(f"{p['skill']}: {p['title']} ({p['url']})" for p in picks) + ".",
        "data": picks,
    }


def upcoming_holidays(ctx: Ctx, args: dict) -> dict:
    from hr.models import Holiday

    employee = ctx.need_employee()
    today = _today()
    rows = list(Holiday.objects.filter(location=employee.location, date__gte=today).order_by("date")[:6])
    if not rows:
        return {"summary": "No more holidays on your location's calendar.", "data": []}
    text = "; ".join(f"{h.date.isoformat()} {h.name}" + (" (regional)" if h.regional else "") for h in rows)
    return {
        "summary": f"Upcoming holidays at {employee.location.name}: {text}.",
        "data": [{"date": h.date.isoformat(), "name": h.name} for h in rows],
    }


def my_people(ctx: Ctx, args: dict) -> dict:
    employee = ctx.need_employee()
    manager = employee.manager.user.full_name if employee.manager_id else None
    buddy = employee.buddy.user.full_name if employee.buddy_id else None
    parts = [f"Your reporting manager is {manager}." if manager else "You have no reporting manager set."]
    parts.append(f"Your buddy is {buddy}." if buddy else "You have no buddy assigned.")
    return {"summary": " ".join(parts), "data": {"manager": manager, "buddy": buddy}}


# ---------------------------------------------------------------- registry
register(
    Tool(
        "onboarding_tracker",
        "HR: joiners who are stuck in onboarding (documents not uploaded, re-upload requested, items allowed after joining with due dates, overdue checklist tasks), with links. Use for: stuck, onboarding tracker, tracker, pending documents, who is stuck, joiners pending.",
        obj({}),
        "hr.compliance",
        ("hr",),
        handler=onboarding_tracker,
    )
)
register(
    Tool(
        "compliance_flags",
        "HR: compliance flags from rules (overdue documents, probation ending within 30 days, missing bank details, leave waiting past the escalation limit). Use for: compliance, flags, probation, bank details, overdue, escalation limit.",
        obj({}),
        "hr.compliance",
        ("hr",),
        handler=compliance_flags,
    )
)
register(
    Tool(
        "check_joiner_documents",
        "HR: the rule-based document checker for one joiner (missing or overdue documents, wrong file types, expiring documents, a name that does not match the profile). Use for: document check, check documents, wrong file, expiring, expired, name mismatch.",
        obj({"person": PERSON}, ["person"]),
        "onboarding.review",
        ("hr",),
        handler=check_joiner_documents,
    )
)
register(
    Tool(
        "draft_offer_letter",
        "HR: draft only the welcome paragraph and role summary of a draft offer letter (terms, pay and legal text stay the fixed template). Use for: offer letter, welcome paragraph, role summary.",
        obj({"person": PERSON}, ["person"]),
        "offers.update",
        ("hr",),
        handler=draft_offer_letter,
    )
)
register(
    Tool(
        "open_hr_tickets",
        "HR: open questions people sent to HR. Use for: tickets, open tickets, questions for hr.",
        obj({}),
        "hr.tickets_manage",
        ("hr",),
        handler=open_hr_tickets,
    )
)
register(
    Tool(
        "propose_hr_ticket",
        "Prepare a question for HR for the person to confirm, when the handbook does not answer it (never sends on its own). Use for: raise ticket, ask hr, contact hr, raise it with hr.",
        obj({"question": {"type": "string", "maxLength": 2000}}, ["question"]),
        "hr.tickets",
        ("employee", "onboarding", "hr", "payroll"),
        kind="write",
        prepare=prepare_ticket,
        execute=execute_ticket,
        approval="HR reads it and answers; you get a notification.",
        intent=r"\b(ticket|raise|ask hr|contact hr|hr se|hr ko|send (?:it )?to hr|escalate to hr|question to hr)\b",
    )
)
register(
    Tool(
        "joining_overview",
        "For a candidate who accepted an offer: the joining checklist, which documents are still needed and how to upload them, the joining date, the reporting manager and what happens next. Use for: checklist, joining date, how, upload documents, what next, happens next, documents needed, what documents, kya documents, documents chahiye, first day, joining, manager, reporting manager.",
        obj({}),
        "onboarding.documents",
        ("onboarding",),
        handler=joining_overview,
    )
)
register(
    Tool(
        "welcome_overview",
        "For a new employee: buddy, reporting manager, first-week plan and the onboarding checklist. Use for: buddy, first week plan, plan for my first week, welcome, my manager, schedule, sessions.",
        obj({}),
        "onboarding.mine",
        ("onboarding",),
        handler=welcome_overview,
    )
)
register(
    Tool(
        "propose_cancel_leave",
        "Prepare cancelling one of the person's own future leaves for them to confirm. Use for: cancel leave, cancel my leave, withdraw leave, cancel.",
        obj({"date": DATE, "when": WHEN}),
        "leave.apply",
        ("employee",),
        kind="write",
        prepare=prepare_cancel_leave,
        execute=execute_cancel_leave,
        approval="Only leave that has not started can be cancelled; your manager is told.",
        intent=r"\b(cancel\w*|withdraw\w*|radd|nahi chahiye)\b",
    )
)
register(
    Tool(
        "propose_regularisation",
        "Prepare an attendance correction for a past day (for example a missed check-out) for the person to confirm; it goes to the manager. Use for: forgot to check out, forgot check out, missed check out, forgot checkout, regularise, regularisation, attendance correction, correct attendance, checkout bhool.",
        obj(
            {
                "date": DATE,
                "when": WHEN,
                "check_in": {"type": "string", "maxLength": 5},
                "check_out": {"type": "string", "maxLength": 5},
                "mode": {"type": "string", "enum": ["office", "remote"]},
                "reason": {"type": "string", "maxLength": 300},
            }
        ),
        "attendance.regularise",
        ("employee",),
        kind="write",
        prepare=prepare_regularisation,
        execute=execute_regularisation,
        approval="Your reporting manager approves or rejects it.",
        intent=r"\b(forg[oe]t\w*|missed|regulari[sz]\w*|correct\w*|bhool\w*|check.?out|check.?in)\b",
    )
)
register(
    Tool(
        "list_payslips",
        "The person's own finalised payslips with links. Use for: payslips, my payslips, all payslips, payslip list, open payslip, download payslip.",
        obj({}),
        "payroll.payslips",
        ("payroll", "employee"),
        pay=True,
        handler=list_payslips,
    )
)
register(
    Tool(
        "explain_pay_change",
        "Explain why the person's own pay changed: loss of pay days, paid leave, overtime, adjustments and corrections with their reasons, from the payroll records. Use for: lower, less, pay lower, salary less, kam, kyun, why pay, deducted, deduction, difference, changed, higher.",
        obj({"month": {"type": "string", "format": "month", "maxLength": 7}}),
        "payroll.payslips",
        ("payroll",),
        pay=True,
        handler=explain_pay_change,
    )
)
register(
    Tool(
        "learning_suggestions",
        "Learning suggestions from the skill graph for the person's next role (curated links only). Use for: learn, learning, courses, course, skills, next role, promotion, grow, upskill.",
        obj({}),
        "career.next_role",
        ("employee",),
        handler=learning_suggestions,
    )
)
register(
    Tool(
        "upcoming_holidays",
        "Upcoming holidays on the person's location calendar. Use for: holidays, holiday, next holiday, holiday list, public holiday, festival.",
        obj({}),
        "hr.read",
        ("employee", "onboarding"),
        handler=upcoming_holidays,
    )
)
register(
    Tool(
        "my_people",
        "The person's reporting manager and buddy. Use for: buddy, my buddy, manager, my manager, reporting manager.",
        obj({}),
        "onboarding.mine",
        ("employee",),
        handler=my_people,
    )
)
