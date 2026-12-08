# ruff: noqa: E501  (handbook text: one sentence per line reads better than wrapped strings)
"""The employee handbook of Lumina Works, a fictional company (Prompt 10, docs/HR.md section 13).

Structured documents: chapter, section, keywords, body and audience. "employee" sections are for everyone
with an employee record (and new joiners); "hr" sections are internal HR procedures, indexed hr-only and
never shown to anyone else. Numbers about leave, shifts and pay are generated from the same defaults the
leave and payroll engines use, so the handbook cannot disagree with them; HIRA also adds the person's own
location's live leave rules when it quotes the leave chapter.

`sync()` writes these sections to `HandbookSection` (insert or update by slug); it never deletes a
section HR added by hand.
"""

from decimal import Decimal

from .defaults import DEFAULT_LEAVE_TYPES, DEFAULT_WORK_POLICY

EMPLOYEE = "employee"
HR = "hr"


def _days(value) -> str:
    value = Decimal(str(value))
    return f"{value.normalize():f}"


def _leave_table() -> str:
    lines = []
    for lt in DEFAULT_LEAVE_TYPES:
        if lt.get("unpaid"):
            lines.append(
                f"{lt['name']}: unpaid, no balance; {lt['min_notice_days']} days' notice; at most "
                f"{lt['max_consecutive_days']} days in one request."
            )
            continue
        quota = _days(lt["yearly_quota"])
        if lt["code"] == "comp_off":
            lines.append(
                f"{lt['name']}: credited by HR when you work on a holiday; at most "
                f"{lt['max_consecutive_days']} days in one request."
            )
            continue
        how = "credited every month" if lt["monthly_accrual"] else "granted on 1 January"
        carry = _days(lt["carry_forward_cap"])
        parts = [f"{lt['name']}: {quota} days a year, {how}"]
        if lt.get("min_notice_days"):
            parts.append(f"{lt['min_notice_days']} day(s)' notice")
        if lt.get("backdate_days"):
            parts.append(f"can be applied up to {lt['backdate_days']} days after")
        if lt.get("max_consecutive_days"):
            parts.append(f"at most {lt['max_consecutive_days']} days in one request")
        parts.append("half days allowed" if lt.get("half_day_allowed") else "no half days")
        parts.append(f"carry forward up to {carry} days" if Decimal(carry) else "no carry forward")
        lines.append(", ".join(parts) + ".")
    return " ".join(lines)


def _shift() -> str:
    wp = DEFAULT_WORK_POLICY
    start, end = wp["shift_start"].strftime("%H:%M"), wp["shift_end"].strftime("%H:%M")
    return (
        f"The general shift is {start} to {end} with {wp['late_grace_minutes']} minutes' grace: a check-in "
        f"more than {wp['late_grace_minutes']} minutes after {start} is marked late, and a check-out more than "
        f"{wp['early_grace_minutes']} minutes before {end} is marked early."
    )


def _pay() -> str:
    from payroll.models import PayPolicy

    days = PayPolicy._meta.get_field("working_days_per_month").default
    hours = PayPolicy._meta.get_field("hours_per_day").default
    return (
        f"Your daily rate is your monthly in-hand pay divided by the location's working days per month "
        f"(default {days}); the hourly rate divides that by the hours per day (default {_days(hours)}). "
        "Each loss-of-pay day deducts one daily rate. Overtime is paid only where the location has switched it "
        "on and your manager approved the hours."
    )


# (chapter, slug, title, keywords, body, audience)
SECTIONS = [
    # ------------------------------------------------------------ 1. Leave policy
    (
        "Leave policy",
        "leave-overview",
        "Leave at Lumina Works",
        "leave types casual sick earned comp off loss of pay quota balance yearly",
        "Every location sets its own leave types and rules; your leave page shows the ones that apply to you. The "
        f"defaults are: {_leave_table()} Joiners get a prorated share from their joining month (the joining month "
        "counts if you join by the 15th).",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "applying",
        "Applying for leave",
        "apply notice approval manager hr approve reject",
        "Apply on the leave page or ask HIRA; you always see the days counted, any rule that is not met and team "
        "clash warnings before you submit. Your reporting manager approves; leave longer than the location's "
        f"threshold (default {_days(DEFAULT_WORK_POLICY['hr_approval_over_days'])} days) also needs HR. If your "
        "manager is on leave, the request goes to their manager. Requests waiting more than "
        f"{DEFAULT_WORK_POLICY['escalate_after_hours']} hours are escalated one level up.",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "leave-cancellation",
        "Cancelling leave",
        "cancel withdraw leave change dates",
        "You can cancel a leave request yourself until its start date, whether it is pending or approved. "
        "Approved days return to your balance at once. To change dates, cancel and apply again.",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "sandwich-rule",
        "Sandwich rule",
        "sandwich weekend holiday between leave counted",
        "When the sandwich rule is on for a leave type, weekends and holidays that fall between two leave days are "
        "counted as leave, including when the leave days are in two separate requests. When it is off, only "
        "working days are counted. Earned leave and loss of pay use the sandwich rule by default.",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "carry-forward",
        "Carry forward and lapse",
        "carry forward lapse year end unused encash",
        "At the start of each year, unused days carry forward up to the cap set for that leave type, and anything "
        "above the cap lapses. Earned leave carries up to 15 days by default; casual and sick leave do not carry "
        "forward. Leave encashment is not offered.",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "sick-documents",
        "Sick leave and medical certificates",
        "sick medical certificate document doctor fever unwell",
        "Sick leave needs no advance notice and can be applied up to 7 days after you were unwell. For sick leave "
        "longer than 2 days, attach a medical certificate (PDF or image). Documents are encrypted and only you, "
        "your approver and HR can open them.",
        EMPLOYEE,
    ),
    (
        "Leave policy",
        "parental-leave",
        "Maternity, paternity and adoption leave",
        "maternity paternity parental adoption baby",
        "Maternity leave follows the Maternity Benefit Act (26 weeks for the first two children); adoption leave is "
        "12 weeks; paternity leave is 10 working days. HR records these directly; they are not self-service leave "
        "types.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 2. Attendance and working hours
    (
        "Attendance and working hours",
        "attendance",
        "Attendance and shifts",
        "attendance check in check out shift timings late early office remote",
        f"Check in and check out on the attendance page and choose office or remote; no location is tracked. "
        f"{_shift()} Each location can set its own shift.",
        EMPLOYEE,
    ),
    (
        "Attendance and working hours",
        "working-hours",
        "Working hours and weekly offs",
        "working hours weekly off saturday sunday breaks overtime long days",
        "A working day is about 9 hours including a one-hour lunch break. Saturdays and Sundays are weekly offs "
        "unless your location says otherwise. Please do not routinely work long days; tell your manager if your "
        "workload needs it.",
        EMPLOYEE,
    ),
    (
        "Attendance and working hours",
        "regularisation",
        "Regularising attendance",
        "regularise regularisation regularize missed forgot check out correction",
        "If you forgot to check out, or worked without checking in, request a regularisation for that day with your "
        "actual times and a reason within 30 days. Your reporting manager approves it; HIRA can prepare the "
        "request for you to confirm.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 3. Work from home
    (
        "Work from home",
        "hybrid-work",
        "Hybrid and remote work",
        "remote hybrid work from home wfh office days",
        "Most teams work hybrid: agree office days with your manager and record remote days when you check in. "
        "Remote (India) roles work fully remote.",
        EMPLOYEE,
    ),
    (
        "Work from home",
        "wfh-setup",
        "Working from home safely",
        "wfh setup internet allowance home office equipment chair",
        "Work from a quiet place with a reliable connection. Company data stays on the company laptop; do not "
        "print confidential documents at home. Ask the IT desk for a monitor or headset if you work remotely more "
        "than two days a week.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 4. Code of conduct
    (
        "Code of conduct",
        "conduct",
        "Code of conduct",
        "conduct ethics respect behaviour professional dress code attire",
        "Treat everyone with respect, act honestly and protect the company's and customers' information. Declare "
        "any conflict of interest, such as a family member at a supplier, to HR. Dress code: smart casual in the "
        "office and formal wear for client meetings.",
        EMPLOYEE,
    ),
    (
        "Code of conduct",
        "gifts",
        "Gifts and conflicts of interest",
        "gift gifts vendor supplier conflict interest",
        "You may accept small gifts of nominal value (up to Rs 1,000) once a year from the same party; decline "
        "anything larger and tell your manager. Outside work that competes with the company needs HR's written "
        "approval.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 5. Anti-harassment and grievances
    (
        "Anti-harassment and grievances",
        "posh",
        "Anti-harassment (POSH)",
        "posh harassment sexual complaint internal committee respect",
        "Harassment of any kind is not tolerated. Complaints of sexual harassment go to the Internal Committee under "
        "the POSH Act, in writing, within 3 months of the incident. The committee keeps the matter confidential and "
        "completes its inquiry within 90 days. Retaliation against anyone who complains is itself misconduct.",
        EMPLOYEE,
    ),
    (
        "Anti-harassment and grievances",
        "grievance",
        "Raising a grievance",
        "grievance complaint concern problem escalate unfair",
        "Raise a concern with your manager first, or with HR if it involves your manager. HR acknowledges a written "
        "grievance within 2 working days and aims to resolve it within 15 working days; you can appeal to the "
        "head of HR. You can also ask HIRA to raise a request to HR.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 6. Expenses
    (
        "Expenses",
        "expenses",
        "Expense claims",
        "expense claim reimbursement receipt bill travel food",
        "Claim approved business expenses within 30 days with itemised receipts. Your manager approves claims; "
        "claims above Rs 25,000 also need the department head. Approved claims are reimbursed with the next pay "
        "cycle.",
        EMPLOYEE,
    ),
    (
        "Expenses",
        "travel",
        "Business travel",
        "travel flight hotel trip per diem booking",
        "Book travel through the travel desk at least 7 days ahead where possible. Economy class for flights under 6 "
        "hours; hotels within the city limit set by finance.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 7. IT and data security
    (
        "IT and data security",
        "it-equipment",
        "Laptop and IT",
        "laptop it equipment vpn email password",
        "You get a laptop and accounts before day one. Keep the laptop encrypted and locked, never share passwords, "
        "and report a lost device to the IT desk the same day.",
        EMPLOYEE,
    ),
    (
        "IT and data security",
        "data-security",
        "Data security",
        "data security confidential customer personal data phishing usb",
        "Customer and employee data stays in approved systems. Never send it to personal email or paste it into "
        "public tools. Report phishing to the IT desk; do not use USB drives for company data.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 8. Holidays
    (
        "Holidays",
        "holiday-calendar",
        "Holidays",
        "holiday holidays festival optional calendar diwali",
        "Each location has its own holiday calendar of national and state holidays, shown on Policies and holidays "
        "(demo data: verify against the official list). Holidays are not counted as leave unless the sandwich rule "
        "applies. If you work on a holiday with your manager's approval, HR credits a comp-off.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 9. Probation and notice period
    (
        "Probation and notice period",
        "probation",
        "Probation",
        "probation confirmation review six months",
        "New joiners are on probation for six months, with check-ins at 30, 60 and 90 days. Your manager confirms "
        "you at the end of probation; it can be extended once by up to three months.",
        EMPLOYEE,
    ),
    (
        "Probation and notice period",
        "notice-period",
        "Notice period and resignation",
        "notice period resign resignation leave the company relieving last day",
        "The notice period is 30 days during probation and 60 days after confirmation. Resign in writing to your "
        "manager and HR. Earned leave cannot be used to shorten the notice period. You get a relieving letter after "
        "handing over and returning company equipment.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ 10. Payroll basics
    (
        "Payroll basics",
        "payroll-basics",
        "How your pay is worked out",
        "pay salary payslip deduction loss of pay overtime daily rate",
        f"{_pay()} Your manager reviews the month; payslips appear on Payslips once the month is finalised. "
        "TalentPath calculates pay but does not pay anyone.",
        EMPLOYEE,
    ),
    (
        "Payroll basics",
        "payroll-corrections",
        "Payslip corrections",
        "payslip wrong correction mistake pay issue",
        "If a finalised payslip is wrong, tell your manager. They request a correction with a reason; the "
        "administrator approves it and it appears as its own line. The original line never changes.",
        EMPLOYEE,
    ),
    (
        "Payroll basics",
        "bank-details",
        "Bank details",
        "bank account ifsc salary account change bank",
        "Your bank details come from the joining documents. To change them, upload the new details as a document "
        "task and HR verifies them before the next pay cycle.",
        EMPLOYEE,
    ),
    # ------------------------------------------------------------ HR-only procedures
    (
        "HR procedures",
        "hr-posh-procedure",
        "POSH inquiry procedure (HR only)",
        "posh inquiry committee procedure investigation hr",
        "On a POSH complaint: acknowledge within 2 working days, pass it to the Internal Committee the same day, "
        "offer interim measures (change of reporting line or seating), keep the file in the restricted HR store, "
        "and file the annual report to the district officer by 31 January.",
        HR,
    ),
    (
        "HR procedures",
        "hr-document-verification",
        "Joining document verification (HR only)",
        "document verification joining kyc pan aadhaar mismatch hr",
        "Check that the name on every document matches the profile, that PAN and ID formats are valid, and that "
        "files are readable. Request a re-upload with a clear reason, or allow after joining with a due date no "
        "later than 30 days after joining. Never copy ID numbers outside TalentPath.",
        HR,
    ),
    (
        "HR procedures",
        "hr-leave-escalation",
        "Handling escalated leave (HR only)",
        "escalated leave pending approval hr decide",
        "Escalated leave appears in Needs attention. Decide it within one working day, preferring the manager's "
        "view; record a reason when rejecting.",
        HR,
    ),
    (
        "HR procedures",
        "hr-probation-confirmation",
        "Probation confirmation (HR only)",
        "probation confirmation letter extend hr",
        "Two weeks before probation ends, ask the manager to confirm or extend. Send the confirmation letter on the "
        "last day of probation; an extension needs a written reason and a review date.",
        HR,
    ),
    (
        "HR procedures",
        "hr-exit-procedure",
        "Exit procedure (HR only)",
        "exit offboarding relieving full and final settlement hr",
        "Record the exit date and reason in TalentPath, collect equipment, revoke access on the last day, and "
        "issue the relieving letter after the manager's handover sign-off.",
        HR,
    ),
]


def sync(model=None) -> int:
    """Insert or update every section above; returns how many rows changed. `model` lets a data migration
    pass its historical model."""
    if model is None:
        from .models import HandbookSection as model

    HandbookSection = model
    changed = 0
    for order, (chapter, slug, title, keywords, body, audience) in enumerate(SECTIONS):
        row, created = HandbookSection.objects.get_or_create(
            slug=slug,
            defaults={
                "title": title,
                "keywords": keywords,
                "body": body,
                "order": order,
                "chapter": chapter,
                "audience": audience,
            },
        )
        if created:
            changed += 1
            continue
        fields = {
            "title": title,
            "keywords": keywords,
            "body": body,
            "order": order,
            "chapter": chapter,
            "audience": audience,
        }
        if any(getattr(row, k) != v for k, v in fields.items()):
            for k, v in fields.items():
                setattr(row, k, v)
            row.save()
            changed += 1
    return changed
