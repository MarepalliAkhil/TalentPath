"""Payslip PDF, standard library only, clearly marked as a demo document (like the offer letter)."""

import io

from core.brand import get_brand
from offers.letter import _hex, _safe

from . import rules


def _pdf(ops: list[str], title: str) -> bytes:
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Title (" + _safe(title).encode("latin-1") + b") /Producer (TalentPath demo) >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R /Info 7 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref)
    )
    return out.getvalue()


def build_payslip_pdf(slip: dict) -> bytes:
    """`slip` is `payroll.services.line_dict(line, with_days=True)` plus `month_label` and `employer`."""
    brand = get_brand()
    colors = brand["colors"]
    ops: list[str] = []

    def text(x, y, value, size=10, font="F1", color=colors["ink"]):
        ops.append(f"BT /{font} {size} Tf {_hex(color)} rg {x} {y} Td ({_safe(value)}) Tj ET")

    def money(paise):
        return rules.rupees_text(paise) if paise is not None else "-"

    ops.append(f"{_hex(colors['primary'])} rg 0 772 595 70 re f")
    text(48, 810, brand["name"], 18, "F2", "#FFFFFF")
    text(48, 790, f"Payslip for {slip['month_label']} - {slip['employer']}", 10, "F1", "#FFFFFF")
    ops.append(
        "BT /F2 40 Tf 0.910 0.910 0.910 rg 0.707 0.707 -0.707 0.707 120 210 Tm "
        "(DEMO DOCUMENT - NOT A REAL PAYSLIP) Tj ET"
    )
    ops.append(f"{_hex(colors['warningSoft'])} rg 48 728 499 28 re f")
    text(
        58,
        738,
        "Demo document: fictional company, fictional pay. No payment was made.",
        9.5,
        "F2",
        colors["warning"],
    )
    emp = slip["employee"]
    y = 700
    for label, value in (
        ("Employee", f"{emp['name']} ({emp['code']})"),
        ("Designation", emp["designation"]),
        ("Month", slip["month_label"]),
    ):
        text(48, y, label, 10, "F2", colors["inkSoft"])
        text(170, y, value)
        y -= 16
    y -= 10
    text(48, y, "Attendance and leave", 12, "F2")
    y -= 18
    for label, key in (
        ("Days worked", "worked_days"),
        ("Paid leave days", "paid_leave_days"),
        ("Holidays", "holidays_days"),
        ("Paid days", "paid_days"),
        ("Unpaid leave days", "unpaid_leave_days"),
        ("Unexplained absences", "absent_days"),
        ("Days before joining", "before_joining_days"),
        ("Loss-of-pay days", "lop_days"),
        ("Hours worked", "hours_worked"),
    ):
        text(48, y, label)
        text(260, y, str(slip.get(key, "")))
        y -= 15
    y -= 10
    text(48, y, "Pay (INR)", 12, "F2")
    y -= 18
    policy = slip["policy"]
    rows = [
        ("Monthly in-hand pay", money(slip["monthly"])),
        (
            f"Daily rate (/{policy['working_days_per_month']} days)",
            money(slip["daily_rate"]),
        ),
        (f"Hourly rate (/{policy['hours_per_day']} h a day)", money(slip["hourly_rate"])),
        ("Loss-of-pay deduction", money(-(slip["lop"] or 0))),
    ]
    if policy["overtime_enabled"]:
        rows.append(("Approved overtime", money(slip["overtime"])))
    if slip.get("adjustment"):
        rows.append((f"Adjustment: {slip.get('adjustment_reason', '')[:50]}", money(slip["adjustment"])))
    rows.append(("Net pay", money(slip["net"])))
    for c in slip.get("corrections", []):
        if c["status"] == "approved":
            rows.append((f"Correction: {c['reason'][:50]}", money(c["amount"])))
    if slip.get("corrections_total"):
        rows.append(("Net pay after corrections", money(slip["net_after_corrections"])))
    for label, value in rows:
        ops.append(f"{_hex(colors['canvasDeep'])} rg 48 {y - 5} 499 0.6 re f")
        bold = label.startswith("Net pay")
        text(48, y, label, 10, "F2" if bold else "F1")
        text(360, y, value, 10, "F2" if bold else "F1")
        y -= 18
    y -= 8
    text(
        48,
        y,
        "Amounts are rounded half up to the nearest paisa. Rules: payroll.rules in the source.",
        8,
        "F1",
        colors["muted"],
    )
    text(
        48,
        40,
        f"Generated by {brand['name']} for demonstration only. "
        "All people, companies and amounts are fictional.",
        8,
        "F1",
        colors["muted"],
    )
    return _pdf(ops, f"Payslip - {slip['month_label']} (demo)")
