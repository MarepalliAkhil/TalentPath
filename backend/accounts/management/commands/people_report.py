"""python manage.py people_report: every real (non-demo) account, its role and status, and which people
dropdowns it can be chosen in. Read only; prints no passwords, tokens or links."""

from django.core.management.base import BaseCommand

from accounts.models import Role, User
from core.demo import DEMO_SUFFIX
from hr.people import STATUS_LABELS, account_status, reporting_line

DROPDOWNS = {
    Role.RECRUITER: "Recruiter",
    Role.HR: "HR contact",
    Role.MANAGER: "Hiring manager, Interview panel, Reporting manager",
}

NEXT_STEP = {
    "invite_pending": "open the newest invite email and set a password (or ask the admin to Resend invite)",
    "deactivated": "reactivate on the People page",
}


class Command(BaseCommand):
    help = "List real accounts with role, status and the dropdowns they appear in (read only)."

    def add_arguments(self, parser):
        parser.add_argument("--candidates", action="store_true", help="Include candidate accounts too.")
        parser.add_argument("--demo", action="store_true", help="Include demo (.example) accounts too.")

    def handle(self, *args, **opts):
        qs = User.objects.select_related("employee__manager__user", "employee__hr_contact").order_by(
            "role", "email"
        )
        if not opts["demo"]:
            qs = qs.exclude(email__endswith=DEMO_SUFFIX)
        if not opts["candidates"]:
            qs = qs.exclude(role=Role.CANDIDATE)
        rows = list(qs)
        if not rows:
            self.stdout.write("No accounts to show. Create staff on the People page (admin) first.")
            return
        for user in rows:
            status = account_status(user)
            emp = getattr(user, "employee", None) if hasattr(user, "employee") else None
            line = f"{user.email:<40} {user.get_role_display():<10} {STATUS_LABELS[status]:<15}"
            if emp is not None:
                line += f" {emp.code or '-':<8} reports to: {reporting_line(emp)['label']}"
            self.stdout.write(line)
            if user.role in DROPDOWNS:
                where = DROPDOWNS[user.role]
                if status == "active":
                    self.stdout.write(f"    can be chosen in: {where}")
                else:
                    self.stdout.write(f"    not choosable yet in {where}: {NEXT_STEP[status]}")
            elif user.role == Role.CANDIDATE:
                self.stdout.write(
                    "    candidate: becomes an employee through an offer and Complete onboarding"
                )
