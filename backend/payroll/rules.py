"""Every payroll rule and rate in one place (Prompt 3, D-97). Calculation only: no payments.

Money is always an integer number of **paise** (1 rupee = 100 paise). Day counts are Decimals in steps of
0.5 (half-day leave). Rounding is **half up to the nearest paisa**, done once per amount from the exact
fraction (never from an already rounded rate), so the same inputs always give the same paise.

Per location (`PayPolicy`, editable on HR settings by HR; defaults below):

* ``working_days_per_month`` (default 22) and ``hours_per_day`` (default 8) define the rates:
  - daily rate  = monthly in-hand pay / working_days_per_month
  - hourly rate = monthly in-hand pay / (working_days_per_month x hours_per_day)
* ``overtime_enabled`` (default **off**) and ``overtime_multiplier`` (default 1.0).

For one employee and one calendar month:

* **paid days** = days worked + paid leave days + holidays (working-day holidays at their location);
* **loss-of-pay (LOP) days** = unpaid leave days + unexplained absences (a past working day with no
  check-in, no sign-in and no approved leave) + working days before the joining date;
* **LOP deduction** = monthly pay x LOP days / working_days_per_month, never more than the monthly pay;
* **overtime** (only when enabled): minutes beyond hours_per_day on each day worked; the manager approves
  how many of them are paid; overtime pay = monthly pay x approved hours x multiplier /
  (working_days_per_month x hours_per_day);
* **net pay** = monthly pay - LOP deduction + overtime pay + the manager's adjustment, never below zero.

Working days after today (an unfinished month) are "upcoming": neither paid days nor LOP yet. A month can be
finalised only after it has ended.
"""

from decimal import ROUND_HALF_UP, Decimal

DEFAULT_WORKING_DAYS = 22
DEFAULT_HOURS_PER_DAY = Decimal("8")
DEFAULT_OVERTIME_ENABLED = False
DEFAULT_OVERTIME_MULTIPLIER = Decimal("1.00")

MIN_MONTHLY_PAISE = 1_000 * 100  # INR 1,000
MAX_MONTHLY_PAISE = 1_00_00_000 * 100  # INR 1 crore
MAX_ADJUSTMENT_PAISE = 10_00_000 * 100  # INR 10 lakh either way
MIN_REASON_CHARS = 10


def round_paise(value: Decimal) -> int:
    """Half up to the nearest paisa."""
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_paise(rupees) -> int:
    """'45000', 45000 or '45000.50' rupees -> paise. Raises ValueError for anything else."""
    value = Decimal(str(rupees).replace(",", "").strip())
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("At most two decimal places.")
    return int(value * 100)


def daily_rate(monthly_paise: int, working_days: int) -> int:
    return round_paise(Decimal(monthly_paise) / Decimal(working_days))


def hourly_rate(monthly_paise: int, working_days: int, hours_per_day: Decimal) -> int:
    return round_paise(Decimal(monthly_paise) / (Decimal(working_days) * Decimal(hours_per_day)))


def lop_deduction(monthly_paise: int, lop_days: Decimal, working_days: int) -> int:
    amount = round_paise(Decimal(monthly_paise) * Decimal(lop_days) / Decimal(working_days))
    return min(amount, monthly_paise)


def overtime_pay(
    monthly_paise: int, minutes: int, working_days: int, hours_per_day: Decimal, multiplier: Decimal
) -> int:
    hours = Decimal(minutes) / Decimal(60)
    return round_paise(
        Decimal(monthly_paise)
        * hours
        * Decimal(multiplier)
        / (Decimal(working_days) * Decimal(hours_per_day))
    )


def net_pay(monthly_paise: int, lop_paise: int, overtime_paise: int, adjustment_paise: int) -> int:
    return max(0, monthly_paise - lop_paise + overtime_paise + adjustment_paise)


def rupees_text(paise: int) -> str:
    """Indian digit grouping with paise: 4512345 -> 'INR 45,123.45'."""
    sign = "-" if paise < 0 else ""
    paise = abs(int(paise))
    whole, frac = divmod(paise, 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"{sign}INR {digits}.{frac:02d}"


# ---------------------------------------------------------------- performance bonus (Prompt 11, D-140)
def bonus_percent(rating: int | None, table: dict) -> int:
    """The % of monthly in-hand pay for a final review rating, from the configured table."""
    if rating is None:
        return 0
    return int(table.get(str(rating), 0))


def bonus_amount(monthly_paise: int, percent: int, cap_paise: int) -> tuple[int, bool]:
    """(amount, capped): percent of the monthly in-hand pay, rounded once, then the cap."""
    raw = round_paise(Decimal(monthly_paise) * Decimal(percent) / Decimal(100))
    if cap_paise and raw > cap_paise:
        return cap_paise, True
    return raw, False
