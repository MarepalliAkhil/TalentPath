"""Payroll: pay entry, monthly drafts, review, finalise, corrections and payslips (Prompt 3).

Rules and rounding: `payroll.rules`. Visibility: the employee (finalised payslips only), their manager
(the person they report to) and admin. Nobody else, HR included, reads pay unless they are that manager.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, prefetch_related_objects
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Role
from core.audit import audit
from hr import worktime
from hr.models import Employee
from interviews.timeutil import today_ist
from notifications.services import notify

from . import rules
from .models import (
    CorrectionStatus,
    PayPolicy,
    PayProfile,
    PayrollCorrection,
    PayrollLine,
    PayrollRun,
    RunStatus,
)


class NotYourPayroll(PermissionDenied):
    default_code = "not_your_payroll"
    default_detail = "Only the employee's manager or admin can do this."


# ---------------------------------------------------------------- settings and months
def policy_for(location) -> PayPolicy:
    policy, _ = PayPolicy.objects.get_or_create(
        location=location,
        defaults={
            "working_days_per_month": rules.DEFAULT_WORKING_DAYS,
            "hours_per_day": rules.DEFAULT_HOURS_PER_DAY,
            "overtime_enabled": rules.DEFAULT_OVERTIME_ENABLED,
            "overtime_multiplier": rules.DEFAULT_OVERTIME_MULTIPLIER,
        },
    )
    return policy


def policy_dict(policy: PayPolicy) -> dict:
    return {
        "working_days_per_month": policy.working_days_per_month,
        "hours_per_day": str(policy.hours_per_day.normalize()),
        "overtime_enabled": policy.overtime_enabled,
        "overtime_multiplier": str(policy.overtime_multiplier),
    }


def parse_month(value: str | None, today: date) -> date:
    if not value:
        return (today.replace(day=1) - timedelta(days=1)).replace(day=1)  # last month by default
    try:
        year, month = (int(p) for p in str(value).split("-")[:2])
        return date(year, month, 1)
    except (TypeError, ValueError):
        raise ValidationError({"month": "Use a month like 2026-10."}) from None


def month_end(month: date) -> date:
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def month_label(month: date) -> str:
    return month.strftime("%B %Y")


# ---------------------------------------------------------------- who may do what
def is_admin(user) -> bool:
    return getattr(user, "role", None) == Role.ADMIN


def manages(user, employee: Employee) -> bool:
    return bool(employee.manager_id and employee.manager.user_id == user.id)


def prepares_unmanaged(user) -> bool:
    """D-165: HR prepares pay for employees without a reporting manager (admin still may)."""
    return getattr(user, "role", None) == Role.HR


def can_manage(user, employee: Employee) -> bool:
    if is_admin(user) or manages(user, employee):
        return True
    return prepares_unmanaged(user) and employee.manager_id is None and employee.user_id != user.id


def can_manage_run(user, run: PayrollRun) -> bool:
    if is_admin(user) or bool(run.manager_id and run.manager.user_id == user.id):
        return True
    return run.manager_id is None and prepares_unmanaged(user)


def team_of(manager: Employee | None):
    qs = Employee.objects.select_related("user", "location", "department", "manager__user").filter(
        user__is_active=True
    )
    return qs.filter(manager=manager) if manager is not None else qs.filter(manager__isnull=True)


# ---------------------------------------------------------------- pay entry
def rate_preview(employee: Employee, monthly_paise: int) -> dict:
    policy = policy_for(employee.location)
    return {
        "monthly_in_hand": monthly_paise,
        "monthly_text": rules.rupees_text(monthly_paise),
        "daily_rate": rules.daily_rate(monthly_paise, policy.working_days_per_month),
        "hourly_rate": rules.hourly_rate(monthly_paise, policy.working_days_per_month, policy.hours_per_day),
        "daily_text": rules.rupees_text(rules.daily_rate(monthly_paise, policy.working_days_per_month)),
        "hourly_text": rules.rupees_text(
            rules.hourly_rate(monthly_paise, policy.working_days_per_month, policy.hours_per_day)
        ),
        "policy": policy_dict(policy),
        "explanation": (
            f"{rules.rupees_text(monthly_paise)} / ({policy.working_days_per_month} working days x "
            f"{policy.hours_per_day.normalize()} hours)"
        ),
    }


def parse_amount(value, field: str = "monthly_in_hand", *, allow_negative: bool = False) -> int:
    try:
        paise = rules.to_paise(value)
    except (ArithmeticError, ValueError, TypeError):
        raise ValidationError({field: "Enter an amount in rupees, for example 45000."}) from None
    if not allow_negative and paise <= 0:
        raise ValidationError({field: "Enter an amount above zero."})
    return paise


def set_pay(employee: Employee, actor, value, request=None) -> PayProfile:
    if not can_manage(actor, employee):
        raise NotYourPayroll()
    paise = parse_amount(value)
    if not rules.MIN_MONTHLY_PAISE <= paise <= rules.MAX_MONTHLY_PAISE:
        raise ValidationError(
            {"monthly_in_hand": "Enter a monthly amount between INR 1,000 and INR 1 crore."}
        )
    profile, created = PayProfile.objects.update_or_create(
        employee=employee, defaults={"monthly_in_hand": str(paise), "set_by": actor}
    )
    audit(request, "payroll.pay_set" if created else "payroll.pay_changed", actor=actor, target=employee)
    return profile


_UNSET = object()


def pay_status(employee: Employee, profile=_UNSET) -> dict:
    if profile is _UNSET:
        profile = PayProfile.objects.filter(employee=employee).first()
    return {
        "set": profile is not None,
        "monthly_in_hand": profile.paise if profile else None,
        "monthly_text": rules.rupees_text(profile.paise) if profile else "",
        "set_at": profile.set_at.isoformat() if profile else None,
    }


def needs_pay(manager_user) -> int:
    """Direct reports (or, for admin, anyone) without a monthly pay yet."""
    qs = Employee.objects.filter(user__is_active=True, pay_profile__isnull=True)
    if not is_admin(manager_user):
        qs = qs.filter(manager__user=manager_user)
    return qs.count()


# ---------------------------------------------------------------- the calculation
def days_text(value: Decimal) -> str:
    """20 -> "20", 17.5 -> "17.5" (days are whole or half)."""
    value = Decimal(value)
    return str(int(value)) if value == value.to_integral_value() else str(value.quantize(Decimal("0.1")))


def compute(
    employee: Employee,
    month: date,
    *,
    today: date,
    approved_overtime_minutes: int = 0,
    adjustment_paise: int = 0,
    policy: PayPolicy | None = None,
    profile=_UNSET,
    days=None,
    bonus_info=_UNSET,
) -> dict:
    """The figures for one person and month. `policy`, `profile`, `days` and `bonus_info` may be passed
    in when they were already loaded for a whole team; the result is the same."""
    policy = policy or policy_for(employee.location)
    if profile is _UNSET:
        profile = PayProfile.objects.filter(employee=employee).first()
    end = month_end(month)
    if days is None:
        days = worktime.employee_days(employee, month, end, today=today)
    half = Decimal("0.5")
    counts = {
        k: Decimal("0")
        for k in ("worked", "paid_leave", "unpaid_leave", "holidays", "absent", "before_joining", "upcoming")
    }
    calendar_working = 0  # working days in the month at the location, holidays not included
    minutes = overtime = 0
    limit = int(policy.hours_per_day * 60)
    day_rows = []
    for day in days:
        if day.kind == "working":
            calendar_working += 1
        if day.kind == "holiday" and not day.before_joining:
            counts["holidays"] += 1
        elif day.kind == "working":
            if day.before_joining:
                counts["before_joining"] += 1
            else:
                rest = Decimal("1") - day.leave
                if day.leave:
                    counts["unpaid_leave" if day.leave_unpaid else "paid_leave"] += day.leave
                if rest:
                    if day.worked:
                        counts["worked"] += rest
                    elif day.date >= today:
                        counts["upcoming"] += rest
                    else:
                        counts["absent"] += rest
        if day.worked:
            minutes += day.minutes
            overtime += max(0, day.minutes - limit)
        day_rows.append(
            {
                "date": day.date.isoformat(),
                "status": day.status,
                "status_label": worktime.STATUS_LABELS[day.status]
                + (" (half day)" if day.leave == half else ""),
                "leave_type": day.leave_type,
                "unpaid": day.leave_unpaid,
                "hours": worktime.hours_text(day.minutes) if day.worked else "",
            }
        )
    paid_days = counts["worked"] + counts["paid_leave"] + counts["holidays"]
    lop_days = counts["unpaid_leave"] + counts["absent"] + counts["before_joining"]
    figures = {
        "month": month.isoformat(),
        "pay_set": profile is not None,
        "policy": policy_dict(policy),
        "calendar_working_days": calendar_working,
        **{f"{k}_days": days_text(v) for k, v in counts.items()},
        "paid_days": days_text(paid_days),
        "lop_days": days_text(lop_days),
        "minutes_worked": minutes,
        "hours_worked": worktime.hours_text(minutes),
        "overtime_minutes": overtime if policy.overtime_enabled else 0,
        "approved_overtime_minutes": min(approved_overtime_minutes, overtime)
        if policy.overtime_enabled
        else 0,
        "days": day_rows,
    }
    if profile is None:
        figures.update({k: None for k in ("monthly", "daily_rate", "hourly_rate", "lop", "overtime", "net")})
        figures.update({"adjustment": adjustment_paise, "bonus": 0, "bonus_rule": None, "items": []})
        return figures
    if bonus_info is _UNSET:
        from .bonus import bonus_inputs

        bonus_info = bonus_inputs([employee], month, today).get(employee.id)
    monthly = profile.paise
    wd, hpd = policy.working_days_per_month, policy.hours_per_day
    lop = rules.lop_deduction(monthly, lop_days, wd)
    ot = (
        rules.overtime_pay(monthly, figures["approved_overtime_minutes"], wd, hpd, policy.overtime_multiplier)
        if policy.overtime_enabled
        else 0
    )
    from . import bonus as bonus_rules

    bonus, bonus_rule = bonus_rules.apply(monthly, bonus_info)
    daily = rules.daily_rate(monthly, wd)
    figures.update(
        {
            "monthly": monthly,
            "daily_rate": daily,
            "hourly_rate": rules.hourly_rate(monthly, wd, hpd),
            "lop": lop,
            "overtime": ot,
            "adjustment": adjustment_paise,
            "bonus": bonus,
            "bonus_rule": bonus_rule,
            "net": rules.net_pay(monthly, lop, ot, adjustment_paise) + bonus,
        }
    )
    # Prompt 11: every line item with the rule and the inputs that produced it (D-140).
    figures["items"] = [
        {
            "key": "monthly",
            "label": "Monthly in-hand pay",
            "amount": monthly,
            "rule": "Entered by the manager",
            "inputs": {},
        },
        {
            "key": "lop",
            "label": "Loss of pay",
            "amount": -lop,
            "rule": "Monthly pay x loss-of-pay days / working days per month",
            "inputs": {"lop_days": figures["lop_days"], "working_days_per_month": wd},
        },
        {
            "key": "overtime",
            "label": "Overtime",
            "amount": ot,
            "rule": "Monthly pay x approved hours x multiplier / (working days x hours per day)",
            "inputs": {
                "approved_minutes": figures["approved_overtime_minutes"],
                "multiplier": str(policy.overtime_multiplier),
                "enabled": policy.overtime_enabled,
            },
        },
        {
            "key": "adjustment",
            "label": "Adjustment",
            "amount": adjustment_paise,
            "rule": "Entered by the manager with a reason",
            "inputs": {},
        },
        {
            "key": "bonus",
            "label": "Performance bonus",
            "amount": bonus,
            "rule": "Rating table % of monthly pay, if loss-of-pay days in the cycle are within the limit, "
            "up to the cap",
            "inputs": bonus_rule or {},
        },
    ]
    return figures


# ---------------------------------------------------------------- runs
def _refresh(run: PayrollRun, today: date) -> PayrollRun:
    """Drafts follow the attendance: recompute every line, add new team members, drop people who left
    the team (draft lines only; finalised runs never change)."""
    _refresh_many([run], today)
    return run


def _refresh_many(runs: list[PayrollRun], today: date) -> None:
    """`_refresh` for several runs of one month at once. The team's records are read once for all of
    them (not per person or per run), and a line is written only when its figures changed."""
    drafts = [run for run in runs if run.status == RunStatus.DRAFT]
    if not drafts:
        return
    if len({run.month for run in drafts}) > 1:
        for month in {run.month for run in drafts}:
            _refresh_many([run for run in drafts if run.month == month], today)
        return
    month = drafts[0].month
    end = month_end(month)
    manager_ids = {run.manager_id for run in drafts}
    who = Q(manager_id__in=[m for m in manager_ids if m is not None])
    if None in manager_ids:
        who |= Q(manager__isnull=True)
    people = list(
        Employee.objects.select_related("user", "location", "department", "manager__user")
        .filter(user__is_active=True, joined_on__lte=end)
        .filter(who)
    )
    members: dict = {}
    for emp in people:
        members.setdefault(emp.manager_id, []).append(emp)
    existing: dict = {}
    for line in PayrollLine.objects.filter(run__in=drafts):
        existing.setdefault(line.run_id, {})[line.employee_id] = line
    profiles = {p.employee_id: p for p in PayProfile.objects.filter(employee_id__in=[e.id for e in people])}
    policies: dict = {}
    days = worktime.team_days(people, month, end, today=today)
    from .bonus import bonus_inputs

    bonuses = bonus_inputs(people, month, today)
    stale = []
    with transaction.atomic():
        for run in drafts:
            lines = existing.get(run.id, {})
            keep = set()
            for emp in members.get(run.manager_id, []):
                line = lines.get(emp.id)
                if line is None:
                    line = PayrollLine.objects.create(run=run, employee=emp)
                if emp.location_id not in policies:
                    policies[emp.location_id] = policy_for(emp.location)
                figures = compute(
                    emp,
                    month,
                    today=today,
                    approved_overtime_minutes=line.approved_overtime_minutes,
                    adjustment_paise=line.adjustment_paise,
                    policy=policies[emp.location_id],
                    profile=profiles.get(emp.id),
                    days=days[emp.id],
                    bonus_info=bonuses.get(emp.id),
                )
                if figures != line.data:
                    line.data = figures
                    line.save(update_fields=["figures", "updated_at"])
                keep.add(line.id)
            stale += [line.id for line in lines.values() if line.id not in keep]
        if stale:
            PayrollLine.objects.filter(id__in=stale).delete()


def runs_for(user, month: date, today: date) -> list[PayrollRun]:
    """The runs this person reviews for a month, created on first look (drafts are recomputed)."""
    if is_admin(user):
        managers = list(
            Employee.objects.filter(reports__user__is_active=True, reports__joined_on__lte=month_end(month))
            .distinct()
            .select_related("user")
        )
        keys = (
            [*managers, None] if team_of(None).filter(joined_on__lte=month_end(month)).exists() else managers
        )
    else:
        me = Employee.objects.filter(user=user).first()
        keys = [me] if me and team_of(me).filter(joined_on__lte=month_end(month)).exists() else []
        if prepares_unmanaged(user) and team_of(None).filter(joined_on__lte=month_end(month)).exists():
            keys.append(None)  # HR prepares the run for people without a reporting manager (D-165)
    if not keys:
        return []
    found = {
        run.manager_id: run
        for run in PayrollRun.objects.select_related(
            "manager__user", "finalised_by", "submitted_by", "hr_approved_by"
        ).filter(month=month, manager_id__in=[k.id for k in keys if k is not None])
    }
    if None in keys:
        orphan = (
            PayrollRun.objects.select_related("finalised_by")
            .filter(month=month, manager__isnull=True)
            .first()
        )
        if orphan:
            found[None] = orphan
    out = []
    for manager in keys:
        run = found.get(manager.id if manager else None)
        if run is None:
            run, _ = PayrollRun.objects.get_or_create(month=month, manager=manager)
        out.append(run)
    _refresh_many(out, today)
    return out


def line_dict(line: PayrollLine, *, with_days: bool = False) -> dict:
    data = line.data
    emp = line.employee
    out = {
        "id": str(line.id),
        "employee": {"id": str(emp.id), "name": emp.name, "code": emp.code, "designation": emp.designation},
        "adjustment_reason": line.adjustment_reason,
        **{k: v for k, v in data.items() if k != "days"},
        "corrections": [correction_dict(c) for c in line.corrections.all()],
    }
    approved = sum(c.amount_paise for c in line.corrections.all() if c.status == CorrectionStatus.APPROVED)
    out["corrections_total"] = approved
    out["net_after_corrections"] = (data.get("net") or 0) + approved if data.get("net") is not None else None
    if with_days:
        out["days"] = data.get("days", [])
    return out


def run_dict(run: PayrollRun, user, today: date) -> dict:
    lines = list(run.lines.select_related("employee__user").prefetch_related("corrections"))
    ready = all(line.data.get("pay_set") for line in lines)
    ended = month_end(run.month) < today
    return {
        "id": str(run.id),
        "month": run.month.strftime("%Y-%m"),
        "month_label": month_label(run.month),
        "manager": run.manager.name if run.manager_id else "People without a manager",
        "status": run.status,
        "status_label": run.get_status_display(),
        "finalised_by": run.finalised_by.full_name if run.finalised_by_id else None,
        "finalised_at": run.finalised_at.isoformat() if run.finalised_at else None,
        "month_ended": ended,
        "can_edit": run.status == RunStatus.DRAFT and can_manage_run(user, run),
        "can_submit": run.status == RunStatus.DRAFT
        and can_manage_run(user, run)
        and ended
        and ready
        and bool(lines),
        "can_hr_decide": run.status == RunStatus.SUBMITTED
        and is_hr(user)
        and not any(line.employee.user_id == user.id for line in lines),
        "can_finalise": run.status == RunStatus.APPROVED and is_admin(user),
        "submitted_by": run.submitted_by.full_name if run.submitted_by_id else None,
        "submitted_at": run.submitted_at.isoformat() if run.submitted_at else None,
        "hr_approved_by": run.hr_approved_by.full_name if run.hr_approved_by_id else None,
        "hr_approved_at": run.hr_approved_at.isoformat() if run.hr_approved_at else None,
        "returned_reason": run.returned_reason,
        "open_flags": run.flags.filter(status="open").count(),
        "finalise_blocker": ""
        if run.status != RunStatus.DRAFT
        else (
            "The month has not ended yet."
            if not ended
            else ("Enter the monthly pay for everyone first." if not ready else "")
        ),
        "totals": {
            "net": sum((line.data.get("net") or 0) for line in lines),
            "lop_days": days_text(sum(Decimal(line.data.get("lop_days", "0")) for line in lines)),
            "paid_days": days_text(sum(Decimal(line.data.get("paid_days", "0")) for line in lines)),
            "minutes_worked": sum(line.data.get("minutes_worked", 0) for line in lines),
        },
        "lines": [line_dict(line) for line in lines],
    }


def get_run(user, pk) -> PayrollRun:
    run = PayrollRun.objects.select_related("manager__user").filter(pk=pk).first()
    if run is None or not can_manage_run(user, run):
        raise NotYourPayroll()
    return run


def get_line(user, pk) -> PayrollLine:
    line = (
        PayrollLine.objects.select_related("run__manager__user", "employee__user", "employee__manager__user")
        .filter(pk=pk)
        .first()
    )
    if line is None or not can_manage_run(user, line.run):
        raise NotYourPayroll()
    return line


def adjust(
    line: PayrollLine, user, *, adjustment, reason: str, overtime_hours=None, request=None
) -> PayrollLine:
    if line.run.status == RunStatus.FINALISED:
        raise ValidationError({"detail": "This payroll is finalised. Ask admin for a correction instead."})
    if line.run.status != RunStatus.DRAFT:
        raise ValidationError(
            {"detail": "This payroll is with HR or admin. Ask HR to return it to change it."}
        )
    paise = parse_amount(
        adjustment if adjustment not in (None, "") else "0", "adjustment", allow_negative=True
    )
    if abs(paise) > rules.MAX_ADJUSTMENT_PAISE:
        raise ValidationError({"adjustment": "An adjustment can be at most INR 10 lakh either way."})
    reason = (reason or "").strip()
    if paise and len(reason) < rules.MIN_REASON_CHARS:
        raise ValidationError({"reason": "Give a reason of at least 10 characters for the adjustment."})
    if overtime_hours not in (None, ""):
        policy = policy_for(line.employee.location)
        if not policy.overtime_enabled:
            raise ValidationError({"overtime_hours": "Overtime is switched off for this location."})
        try:
            minutes = int(Decimal(str(overtime_hours)) * 60)
        except (ArithmeticError, ValueError):
            raise ValidationError({"overtime_hours": "Enter hours, for example 4.5."}) from None
        if minutes < 0 or minutes > line.data.get("overtime_minutes", 0):
            raise ValidationError({"overtime_hours": "Approve at most the overtime recorded."})
        line.approved_overtime_minutes = minutes
    line.adjustment = str(paise)
    line.adjustment_reason = reason if paise else ""
    line.save()
    _refresh(line.run, today_ist(timezone.now()))
    line.refresh_from_db()
    audit(request, "payroll.line_adjusted", actor=user, target=line, has_adjustment=bool(paise))
    return line


def is_hr(user) -> bool:
    return getattr(user, "role", None) == Role.HR


def can_view_run(user, run: PayrollRun) -> bool:
    """The manager (and admin) always; HR once the manager has submitted it (to approve it, D-141)."""
    return can_manage_run(user, run) or (
        is_hr(user) and run.status in (RunStatus.SUBMITTED, RunStatus.APPROVED, RunStatus.FINALISED)
    )


def submit(run: PayrollRun, user, *, today: date, request=None) -> PayrollRun:
    """Step 1 of 3: the manager submits the prepared run to HR. Figures freeze here."""
    from . import anomalies

    if not can_manage_run(user, run):
        raise NotYourPayroll()
    with transaction.atomic():
        run = PayrollRun.objects.select_for_update().get(pk=run.pk)
        if run.status != RunStatus.DRAFT:
            raise ValidationError({"detail": "This payroll is already submitted."})
        if month_end(run.month) >= today:
            raise ValidationError({"detail": "A month can be submitted only after it has ended."})
        _refresh(run, today)
        lines = list(run.lines.select_related("employee__user"))
        if not lines:
            raise ValidationError({"detail": "There is nobody in this payroll."})
        if not all(line.data.get("pay_set") for line in lines):
            raise ValidationError({"detail": "Enter the monthly pay for everyone first."})
        run.status, run.submitted_by, run.submitted_at = RunStatus.SUBMITTED, user, timezone.now()
        run.returned_reason = ""
        run.save(update_fields=["status", "submitted_by", "submitted_at", "returned_reason"])
        flags = anomalies.refresh(run)
        audit(request, "payroll.submitted", actor=user, target=run, lines=len(lines), flags=len(flags))
    from accounts.models import User as UserModel

    for person in UserModel.objects.filter(role=Role.HR, is_active=True):
        notify(
            person,
            kind="payroll_submitted",
            title=f"Payroll for {month_label(run.month)} is waiting for your approval",
            body=f"{run.manager.name if run.manager_id else 'People without a manager'}: "
            f"{len(lines)} people.",
            link="/payroll",
        )
    return run


def hr_decide(run: PayrollRun, user, *, approve: bool, note: str = "", request=None) -> PayrollRun:
    """Step 2 of 3: HR approves (every anomaly flag decided first) or returns the run to the manager."""
    from . import anomalies

    if not is_hr(user):
        raise NotYourPayroll("Only HR approves payroll.")
    with transaction.atomic():
        run = (
            PayrollRun.objects.select_for_update(of=("self",)).select_related("manager__user").get(pk=run.pk)
        )
        if run.status != RunStatus.SUBMITTED:
            raise ValidationError({"detail": "This payroll is not waiting for HR."})
        if run.lines.filter(employee__user=user).exists():
            raise ValidationError({"detail": "Your own pay is in this run: another HR person approves it."})
        if run.submitted_by_id == user.id:
            raise ValidationError({"detail": "You prepared this payroll: another HR person approves it."})
        note = (note or "").strip()
        if not approve:
            if len(note) < rules.MIN_REASON_CHARS:
                raise ValidationError({"note": "Tell the manager what to fix (at least 10 characters)."})
            run.status, run.returned_reason = RunStatus.DRAFT, note[:1000]
            run.save(update_fields=["status", "returned_reason"])
            audit(request, "payroll.returned", actor=user, target=run)
            if run.manager_id:
                notify(
                    run.manager.user,
                    kind="payroll_returned",
                    title=f"HR returned payroll for {month_label(run.month)}",
                    body=note[:200],
                    link="/payroll",
                )
            return run
        anomalies.refresh(run)
        if anomalies.open_flags(run).exists():
            raise ValidationError({"detail": "Resolve or acknowledge every anomaly flag first."})
        run.status, run.hr_approved_by, run.hr_approved_at = RunStatus.APPROVED, user, timezone.now()
        run.save(update_fields=["status", "hr_approved_by", "hr_approved_at"])
        audit(request, "payroll.hr_approved", actor=user, target=run)
    return run


def finalise(run: PayrollRun, user, *, today: date, request=None) -> PayrollRun:
    """Step 3 of 3: admin finalises and locks. Payslips appear and employees are told. After this only
    an admin-approved correction changes what a person is paid."""
    if not is_admin(user):
        raise NotYourPayroll("Only admin finalises and locks payroll.")
    with transaction.atomic():
        run = PayrollRun.objects.select_for_update().get(pk=run.pk)
        if run.status == RunStatus.FINALISED:
            raise ValidationError({"detail": "This payroll is already finalised."})
        if run.status != RunStatus.APPROVED:
            raise ValidationError({"detail": "HR has not approved this payroll yet."})
        lines = list(run.lines.select_related("employee__user"))
        run.status, run.finalised_by, run.finalised_at = RunStatus.FINALISED, user, timezone.now()
        run.save(update_fields=["status", "finalised_by", "finalised_at"])
        audit(request, "payroll.finalised", actor=user, target=run, lines=len(lines))

    def tell():
        for line in lines:
            notify(
                line.employee.user,
                kind="payslip_ready",
                title=f"Your payslip for {month_label(run.month)} is ready",
                body="Open Payroll to read the breakdown and download the payslip (a demo document).",
                link="/payroll",
            )

    transaction.on_commit(tell)
    return run


def complete_run(run: PayrollRun, manager, hr, admin, *, today: date) -> PayrollRun:
    """All three steps, every open flag acknowledged by `hr` (seed data and tests)."""
    from . import anomalies

    run = submit(run, manager, today=today)
    for flag in anomalies.open_flags(run):
        anomalies.decide(flag, hr, decision="acknowledged", note="Checked in the demo data.")
    run = hr_decide(run, hr, approve=True)
    return finalise(run, admin, today=today)


def review_queue(user):
    """Runs waiting for HR or admin, newest month first."""
    statuses = [RunStatus.SUBMITTED] if is_hr(user) else [RunStatus.APPROVED, RunStatus.SUBMITTED]
    return PayrollRun.objects.filter(status__in=statuses).select_related("manager__user").order_by("-month")


# ---------------------------------------------------------------- corrections after finalising
def correction_dict(c: PayrollCorrection) -> dict:
    return {
        "id": str(c.id),
        "amount": c.amount_paise,
        "amount_text": rules.rupees_text(c.amount_paise),
        "reason": c.reason,
        "status": c.status,
        "status_label": c.get_status_display(),
        "requested_by": c.requested_by.full_name if c.requested_by_id else None,
        "decided_by": c.decided_by.full_name if c.decided_by_id else None,
        "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "decision_note": c.decision_note,
        "created_at": c.created_at.isoformat(),
    }


def request_correction(line: PayrollLine, user, *, amount, reason: str, request=None) -> PayrollCorrection:
    if line.run.status != RunStatus.FINALISED:
        raise ValidationError({"detail": "Corrections are for finalised payroll; edit the draft instead."})
    paise = parse_amount(amount, "amount", allow_negative=True)
    if paise == 0 or abs(paise) > rules.MAX_ADJUSTMENT_PAISE:
        raise ValidationError({"amount": "Enter a non-zero amount of at most INR 10 lakh either way."})
    reason = (reason or "").strip()
    if len(reason) < rules.MIN_REASON_CHARS:
        raise ValidationError({"reason": "Give a reason of at least 10 characters."})
    correction = PayrollCorrection.objects.create(
        line=line, amount=str(paise), reason=reason, requested_by=user
    )
    audit(request, "payroll.correction_requested", actor=user, target=correction)
    from accounts.models import User

    for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
        notify(
            admin,
            kind="payroll_correction",
            title="A payroll correction is waiting for you",
            body="Open Payroll to approve or reject it.",
            link="/payroll",
        )
    return correction


def decide_correction(correction: PayrollCorrection, user, *, approve: bool, note: str = "", request=None):
    if not is_admin(user):
        raise NotYourPayroll("Only admin approves payroll corrections.")
    if correction.status != CorrectionStatus.PENDING:
        raise ValidationError({"detail": "This correction has already been decided."})
    if not approve and len((note or "").strip()) < rules.MIN_REASON_CHARS:
        raise ValidationError({"note": "Give a reason of at least 10 characters for rejecting it."})
    correction.status = CorrectionStatus.APPROVED if approve else CorrectionStatus.REJECTED
    correction.decided_by, correction.decided_at = user, timezone.now()
    correction.decision_note = (note or "").strip()
    correction.save()
    audit(request, "payroll.correction_decided", actor=user, target=correction, approved=approve)
    if approve:
        notify(
            correction.line.employee.user,
            kind="payslip_ready",
            title=f"Your payslip for {month_label(correction.line.run.month)} has a correction",
            body="Open Payroll to see the corrected payslip.",
            link="/payroll",
        )
    return correction


def pending_corrections(user):
    qs = PayrollCorrection.objects.select_related(
        "line__employee__user", "line__run", "requested_by", "decided_by"
    ).filter(status=CorrectionStatus.PENDING)
    if is_admin(user):
        return qs
    return qs.filter(line__run__manager__user=user)


# ---------------------------------------------------------------- the employee's own payslips
def my_payslips(user):
    return (
        PayrollLine.objects.select_related(
            "run", "employee__user", "employee__department", "employee__location"
        )
        .prefetch_related("corrections")
        .filter(employee__user=user, run__status=RunStatus.FINALISED)
        .order_by("-run__month")
    )


def payslip_line(user, pk) -> PayrollLine:
    """The employee's own finalised line, or any line the manager or admin can see."""
    line = (
        PayrollLine.objects.select_related(
            "run__manager__user", "employee__user", "employee__department", "employee__location"
        )
        .filter(pk=pk)
        .first()
    )
    if line is None:
        raise NotYourPayroll()
    own = line.employee.user_id == user.id and line.run.status == RunStatus.FINALISED
    if not (own or can_manage_run(user, line.run)):
        raise NotYourPayroll()
    return line


# ---------------------------------------------------------------- charts
def history(user, *, months: int, today: date) -> list[dict]:
    """Per month: team cost, paid versus LOP days and hours, for the runs this person reviews."""
    last = parse_month(None, today)
    out = []
    month = last
    seq = []
    for _ in range(months):
        seq.insert(0, month)
        month = (month - timedelta(days=1)).replace(day=1)
    for m in seq:
        runs = runs_for(user, m, today)
        prefetch_related_objects(runs, "lines")
        lines = [line for run in runs for line in run.lines.all()]
        out.append(
            {
                "month": m.strftime("%Y-%m"),
                "label": m.strftime("%b %Y"),
                "status": "finalised"
                if runs and all(r.status == RunStatus.FINALISED for r in runs)
                else "draft",
                "people": len(lines),
                "cost": sum((line.data.get("net") or 0) for line in lines),
                "paid_days": float(sum(Decimal(line.data.get("paid_days", "0")) for line in lines)),
                "lop_days": float(sum(Decimal(line.data.get("lop_days", "0")) for line in lines)),
                "hours": round(sum(line.data.get("minutes_worked", 0) for line in lines) / 60, 1),
            }
        )
    return out


def team_pay(user) -> list[dict]:
    """Direct reports (admin: everyone) with their pay status, for the pay entry list."""
    qs = Employee.objects.select_related("user", "location", "manager__user").filter(user__is_active=True)
    if prepares_unmanaged(user):
        qs = qs.filter(Q(manager__user=user) | Q(manager__isnull=True)).exclude(user=user)
    elif not is_admin(user):
        qs = qs.filter(manager__user=user)
    profiles = {p.employee_id: p for p in PayProfile.objects.filter(employee__in=qs)}
    return [
        {
            "id": str(e.id),
            "name": e.name,
            "code": e.code,
            "designation": e.designation,
            "joined_on": e.joined_on.isoformat(),
            "manager": e.manager.name if e.manager_id else None,
            "pay": pay_status(e, profiles.get(e.id)),
        }
        for e in qs.order_by("user__full_name")
    ]


__all__ = ["Q"]
