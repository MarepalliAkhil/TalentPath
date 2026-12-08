"""Performance bonus inputs (Prompt 11, D-140). Deterministic: no AI is involved.

A review approved by HR in month M pays its bonus in the payroll for month M + 1:
  percent = the configured table for the final rating (HR's calibrated rating, else the manager's);
  base    = the monthly in-hand pay on the line;
  amount  = percent of base, rounded half up once, then the cap;
  condition: loss-of-pay days inside the review cycle must not exceed the configured maximum.
Every input is stored on the payroll line next to the amount, so each figure can be traced.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

from hr import worktime
from interviews.timeutil import IST

from . import rules
from .models import PayRules


def pay_rules() -> PayRules:
    found = PayRules.objects.order_by("updated_at").first()
    return found or PayRules.objects.create()


def _prev_month(month: date) -> date:
    return (month - timedelta(days=1)).replace(day=1)


def lop_days_between(employee, start: date, end: date, today: date) -> Decimal:
    """Unpaid leave plus absences on working days (after joining), the same rules as payroll."""
    if end < start:
        return Decimal("0")
    total = Decimal("0")
    for day in worktime.employee_days(employee, start, end, today=today):
        if day.kind != "working" or day.before_joining:
            continue
        if day.leave and day.leave_unpaid:
            total += day.leave
        rest = Decimal("1") - day.leave
        if rest and not day.worked and day.date < today:
            total += rest
    return total


def bonus_inputs(employees, month: date, today: date, config: PayRules | None = None) -> dict:
    """{employee_id: {"review": Review, "rating", "percent", "lop_days", ...}} for everyone whose review
    HR approved in the month before `month`. People without one are not in the result."""
    from performance.models import Review, ReviewStatus

    config = config or pay_rules()
    if not config.bonus_enabled:
        return {}
    prev = _prev_month(month)
    lower = datetime.combine(prev, datetime.min.time(), tzinfo=IST)
    upper = datetime.combine(month, datetime.min.time(), tzinfo=IST)
    ids = [e.id for e in employees]
    out = {}
    reviews = Review.objects.filter(
        employee_id__in=ids, status=ReviewStatus.APPROVED, approved_at__gte=lower, approved_at__lt=upper
    ).select_related("cycle", "employee__location")
    for review in reviews.order_by("approved_at"):
        cycle = review.cycle
        lop = lop_days_between(
            review.employee, cycle.starts_on, min(cycle.ends_on, today - timedelta(days=1)), today
        )
        out[review.employee_id] = {
            "review_id": str(review.id),
            "cycle": cycle.name,
            "rating": review.rating,
            "percent": rules.bonus_percent(review.rating, config.bonus_percent_by_rating),
            "lop_days_in_cycle": str(lop),
            "max_lop_days": str(config.bonus_max_lop_days),
            "cap": config.bonus_cap_paise,
            "eligible": lop <= config.bonus_max_lop_days,
        }
    return out


def apply(monthly: int, info: dict | None) -> tuple[int, dict | None]:
    """The bonus amount for one line and the rule record stored with it."""
    if not info:
        return 0, None
    if not info["eligible"]:
        record = {
            **info,
            "amount": 0,
            "capped": False,
            "reason": "Loss-of-pay days in the cycle are above the limit.",
        }
        return 0, record
    amount, capped = rules.bonus_amount(monthly, info["percent"], info["cap"])
    record = {
        **info,
        "base": monthly,
        "amount": amount,
        "capped": capped,
        "reason": f"Rating {info['rating']} in {info['cycle']}: {info['percent']} % of the monthly in-hand "
        "pay" + (", capped" if capped else ""),
    }
    return amount, record
