"""Payroll anomaly checks (Prompt 11, D-142). Statistics and rules, no AI.

Run when a manager submits a run (and again whenever HR or admin opens the queue while it waits):
- pay change: this month's net differs from the person's own last 6 finalised months by more than the
  configured percent of their average (and, with 3 or more months, also by more than 3 standard
  deviations when those vary);
- hours: overtime far above the team (more than the configured z-score over the team's mean, and above a
  minimum, with at least 3 people);
- the same bank account on two employees (compared by a keyed hash, never shown);
- payroll for someone who has exited;
- a bonus without an approved review;
- an adjustment without a reason.
Each flag keeps its decision (resolved or acknowledged, with a note) when the run is checked again; a
flag whose condition is gone becomes "no longer applies". HR must decide every open flag before
approving the run.
"""

import hashlib
import hmac
import json
import statistics
from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.audit import audit

from . import rules
from .bonus import pay_rules
from .models import AnomalyFlag, FlagStatus, PayrollLine, PayrollRun, RunStatus

LABELS = {
    "pay_change": "Pay changed a lot from the person's usual pay",
    "overtime_outlier": "Hours far above the team",
    "shared_bank_account": "Same bank account on two employees",
    "exited_employee": "Payroll for someone who has exited",
    "bonus_without_review": "Bonus without an approved review",
    "adjustment_without_reason": "Adjustment without a reason",
}


def _account_key(employee) -> str | None:
    """A keyed hash of the employee's approved bank account number (from joining documents)."""
    from hr.models import DocKind, OnboardingDocument

    if not employee.hired_from_id:
        return None
    doc = OnboardingDocument.objects.filter(
        application_id=employee.hired_from.application_id, kind=DocKind.BANK_DETAILS
    ).first()
    if doc is None or not doc.form_data:
        return None
    try:
        account = "".join(ch for ch in str(json.loads(doc.form_data).get("account", "")) if ch.isalnum())
    except (TypeError, ValueError):
        return None
    if not account:
        return None
    return hmac.new(settings.SECRET_KEY.encode(), account.encode(), hashlib.sha256).hexdigest()


def detect(run: PayrollRun) -> list[dict]:
    """Every flag for the run as plain dicts (line id or None, code, message, metrics)."""
    from performance.models import Review, ReviewStatus

    config = pay_rules()
    lines = list(run.lines.select_related("employee__user", "employee__hired_from"))
    found = []

    def flag(line, code, message, **metrics):
        found.append({"line": line, "code": code, "message": message[:300], "metrics": metrics})

    # Pay change against the person's own history.
    for line in lines:
        net = line.data.get("net")
        if net is None:
            continue
        history = [
            (old.data.get("net") or 0)
            for old in PayrollLine.objects.filter(
                employee=line.employee, run__status=RunStatus.FINALISED, run__month__lt=run.month
            ).order_by("-run__month")[:6]
            if old.data.get("net") is not None
        ]
        if not history:
            continue
        mean = statistics.mean(history)
        if mean <= 0:
            continue
        change = (net - mean) / mean * 100
        stdev = statistics.pstdev(history) if len(history) >= 3 else 0
        z = (net - mean) / stdev if stdev else None
        if abs(change) > config.anomaly_pay_change_percent and (z is None or abs(z) > 3):
            flag(
                line,
                "pay_change",
                f"{line.employee.name}: net {rules.rupees_text(net)} is {abs(change):.0f} % "
                f"{'above' if change > 0 else 'below'} their average of the last {len(history)} months "
                f"({rules.rupees_text(round(mean))}).",
                net=net,
                mean=round(mean),
                change_percent=round(change, 1),
                months=len(history),
                z=round(z, 2) if z is not None else None,
            )
    # Overtime far above the team.
    minutes = {line.id: int(line.data.get("overtime_minutes") or 0) for line in lines}
    if len(minutes) >= 3:
        mean = statistics.mean(minutes.values())
        stdev = statistics.pstdev(minutes.values())
        for line in lines:
            m = minutes[line.id]
            if stdev and m >= config.anomaly_min_overtime_minutes:
                others = [v for k, v in minutes.items() if k != line.id]
                o_mean = statistics.mean(others)
                o_stdev = statistics.pstdev(others) or 1
                z = (m - o_mean) / o_stdev
                if z > float(config.anomaly_overtime_z):
                    flag(
                        line,
                        "overtime_outlier",
                        f"{line.employee.name}: {m // 60} h overtime this month; the rest of the team "
                        f"averages {o_mean / 60:.1f} h (z-score {z:.1f}).",
                        minutes=m,
                        team_mean=round(o_mean),
                        z=round(z, 2),
                    )
    # Same bank account on two employees (anywhere in the company).
    from hr.models import Employee

    keys: dict = {}
    for emp in Employee.objects.filter(user__is_active=True).select_related("hired_from"):
        key = _account_key(emp)
        if key:
            keys.setdefault(key, []).append(emp)
    for line in lines:
        key = _account_key(line.employee)
        others = [e for e in keys.get(key, []) if e.id != line.employee_id] if key else []
        if others:
            flag(
                line,
                "shared_bank_account",
                f"{line.employee.name}: the same bank account is on file for "
                f"{', '.join(e.name for e in others)}.",
                others=[str(e.id) for e in others],
            )
    for line in lines:
        user = line.employee.user
        if getattr(user, "lifecycle_status", "") == "exited" or line.employee.status == "exited":
            flag(line, "exited_employee", f"{line.employee.name} has exited but is in this payroll.")
        rule = line.data.get("bonus_rule") or {}
        if (line.data.get("bonus") or 0) > 0:
            review = (
                Review.objects.filter(pk=rule.get("review_id")).first() if rule.get("review_id") else None
            )
            if review is None or review.status != ReviewStatus.APPROVED:
                flag(
                    line,
                    "bonus_without_review",
                    f"{line.employee.name}: a bonus with no approved review behind it.",
                )
        if line.adjustment_paise and len((line.adjustment_reason or "").strip()) < rules.MIN_REASON_CHARS:
            flag(
                line,
                "adjustment_without_reason",
                f"{line.employee.name}: adjustment {rules.rupees_text(line.adjustment_paise)} has no reason.",
            )
    return found


def refresh(run: PayrollRun) -> list[AnomalyFlag]:
    """Store the current flags, keeping earlier decisions; flags that no longer apply are marked so."""
    current = detect(run)
    seen = set()
    for f in current:
        line_id = f["line"].id if f["line"] else None
        obj, created = AnomalyFlag.objects.get_or_create(
            run=run,
            line_id=line_id,
            code=f["code"],
            defaults={"message": f["message"], "metrics": f["metrics"]},
        )
        if not created:
            obj.message, obj.metrics = f["message"], f["metrics"]
            if obj.status == FlagStatus.CLEARED:
                obj.status = FlagStatus.OPEN
            obj.save(update_fields=["message", "metrics", "status"])
        seen.add(obj.id)
    AnomalyFlag.objects.filter(run=run).exclude(id__in=seen).update(status=FlagStatus.CLEARED)
    return list(run.flags.all())


def open_flags(run: PayrollRun):
    return run.flags.filter(status=FlagStatus.OPEN)


def flag_dict(f: AnomalyFlag) -> dict:
    return {
        "id": str(f.id),
        "run": str(f.run_id),
        "line": str(f.line_id) if f.line_id else None,
        "code": f.code,
        "label": LABELS.get(f.code, f.code),
        "message": f.message,
        "metrics": f.metrics,
        "status": f.status,
        "status_label": f.get_status_display(),
        "note": f.note,
        "decided_by": f.decided_by.full_name if f.decided_by_id else None,
        "decided_at": f.decided_at.isoformat() if f.decided_at else None,
    }


def decide(flag: AnomalyFlag, user, *, decision: str, note: str, request=None) -> AnomalyFlag:
    if decision not in (FlagStatus.RESOLVED, FlagStatus.ACKNOWLEDGED):
        raise ValidationError({"decision": "Choose resolved or acknowledged."})
    if flag.status not in (FlagStatus.OPEN, FlagStatus.RESOLVED, FlagStatus.ACKNOWLEDGED):
        raise ValidationError({"detail": "This flag no longer applies."})
    if flag.run.status not in (RunStatus.SUBMITTED, RunStatus.APPROVED):
        raise ValidationError({"detail": "Flags are decided while the run waits for HR."})
    note = (note or "").strip()
    if len(note) < rules.MIN_REASON_CHARS:
        raise ValidationError({"note": "Write what you checked (at least 10 characters)."})
    flag.status, flag.note = decision, note[:1000]
    flag.decided_by, flag.decided_at = user, timezone.now()
    flag.save()
    audit(request, "payroll.anomaly_decided", actor=user, target=flag, decision=decision, code=flag.code)
    return flag


def money(value) -> Decimal:
    return Decimal(value or 0)
