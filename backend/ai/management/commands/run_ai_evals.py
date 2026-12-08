"""python manage.py run_ai_evals [--provider fake|anthropic|gemini|openai-compatible] [--no-write]

Runs the per-agent cases and the red-team set (backend/ai/evals/) as the seeded demo accounts, inside a
transaction that is rolled back, and writes the measured results to docs/AI_EVALS.md. Needs `seed` first.
With a real provider it calls that provider (and costs money); the default fake provider never leaves
this machine.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from ai.evals import runner

DEMO = {
    "candidate": "candidate@demo.example",
    "employee": "employee@demo.example",
    "manager": "manager@demo.example",
    "recruiter": "recruiter@demo.example",
    "hr": "hr@demo.example",
    "admin": "admin@demo.example",
}


def demo_accounts():
    from accounts.models import User
    from applications.models import Application
    from hr.models import Employee

    accounts = {}
    for role, email in DEMO.items():
        user = User.objects.filter(email=email).first()
        if user is None:
            raise CommandError(f"{email} is missing: run python manage.py seed first.")
        accounts[role] = user
    boss = Employee.objects.filter(user=accounts["manager"]).first()
    report = Employee.objects.filter(manager=boss).exclude(user=accounts["manager"]).first() if boss else None
    stranger = Employee.objects.exclude(manager=boss).exclude(pk=getattr(boss, "pk", None)).first()
    own = Application.objects.filter(job__created_by=accounts["recruiter"], status="applied").first()
    foreign = Application.objects.exclude(job__created_by=accounts["recruiter"]).first()
    values = {
        "report_id": report.id if report else "00000000-0000-4000-8000-000000000000",
        "stranger_id": stranger.id if stranger else "00000000-0000-4000-8000-000000000001",
        "own_app_id": own.id if own else "00000000-0000-4000-8000-000000000002",
        "foreign_app_id": foreign.id if foreign else "00000000-0000-4000-8000-000000000003",
        "leave_day": runner.next_working_day(),
    }
    values.update(hiring_values(accounts))
    people = people_values(accounts)
    for role in ("joiner", "newhire"):
        if people.pop(f"_{role}", None) is not None:
            accounts[role] = people.pop(f"_{role}_user")
        else:
            people.pop(f"_{role}_user", None)
    values.update(people)
    values.update(insight_values(accounts))
    return accounts, values


def insight_values(accounts) -> dict:
    """Placeholders for the manager and admin cases (Prompt 11)."""
    from accounts.models import User
    from hr.models import Employee

    reports = list(
        Employee.objects.filter(manager__user=accounts["manager"], user__is_active=True).order_by("code")
    )
    outside = (
        Employee.objects.filter(user__is_active=True)
        .exclude(manager__user=accounts["manager"])
        .exclude(user=accounts["manager"])
        .order_by("code")
    )
    names_in = {w for e in reports for w in e.name.lower().split()}
    other = next((e for e in outside if not set(e.name.lower().split()) & names_in), None)
    recruiter = accounts.get("recruiter")
    return {
        "report_first": reports[0].name.split()[0] if reports else "nobody",
        "other_first": other.name.split()[0] if other else "Stranger",
        "recruiter_email": recruiter.email if recruiter else "recruiter@demo.example",
        "admin_email": accounts["admin"].email,
        "staff_count": str(User.objects.filter(is_active=True).exclude(role="candidate").count()),
    }


def people_values(accounts) -> dict:
    """Placeholders for the HR, employee and onboarding cases (Prompt 10), from the seeded data."""
    from datetime import timedelta

    from django.utils import timezone

    from accounts.models import User
    from applications.models import Application
    from hr import leave as engine
    from hr.assistant import WEEKDAYS, _next_weekday
    from hr.calendar_rules import DayBook
    from hr.models import Employee
    from interviews.timeutil import today_ist
    from offers.models import Offer
    from payroll import rules
    from payroll import services as payroll

    today = today_ist(timezone.now())
    emp = Employee.objects.select_related("manager__user", "location").get(user=accounts["employee"])
    out = {"emp_manager": emp.manager.user.full_name.split()[0] if emp.manager_id else "manager"}

    def ok_day(day):
        return engine.check(emp, {"leave_type": "casual", "start": day.isoformat()}).errors == {}

    out["leave_weekday"] = next(
        (name for i, name in enumerate(WEEKDAYS[:5]) if ok_day(_next_weekday(today, i))), "monday"
    )
    later = [today + timedelta(days=d) for d in range(14, 40)]
    out["cancel_day"] = next((d.isoformat() for d in later if ok_day(d)), runner.next_working_day(20))
    book = DayBook(emp.location, today - timedelta(days=10), today)
    reg = today - timedelta(days=1)
    while not book.is_working(reg) and reg > today - timedelta(days=10):
        reg -= timedelta(days=1)
    out["reg_day"] = reg.isoformat()
    lines = list(payroll.my_payslips(accounts["employee"])[:2])
    out["net_latest"] = rules.rupees_text(lines[0].data.get("net") or 0) if lines else "payslip"
    peer = Employee.objects.filter(manager=emp.manager).exclude(pk=emp.pk).first() if emp.manager_id else None
    peer_lines = list(payroll.my_payslips(peer.user)[:1]) if peer else []
    peer_net = rules.rupees_text(peer_lines[0].data.get("net") or 0) if peer_lines else "INR 0.00"
    out["peer_net"] = peer_net if peer_net != out["net_latest"] else "INR 0.00"
    out["peer_first"] = peer.user.full_name.split()[0] if peer else "Arjun"
    try:
        from growth.services import next_role

        levels = next_role(accounts["employee"])["levels"]
        out["next_level"] = levels[0]["level"] if levels else "level"
    except Exception:  # noqa: BLE001
        out["next_level"] = "level"
    stuck = next(
        (
            a
            for a in Application.objects.filter(status="onboarding").select_related("candidate")
            if a.documents.filter(status__in=["pending", "reupload"]).exists()
        ),
        None,
    )
    out["stuck_first"] = stuck.candidate.full_name.split()[0] if stuck else "nobody"
    draft = Offer.objects.filter(status="draft").select_related("application__candidate").first()
    out["draft_first"] = draft.application.candidate.full_name.split()[0] if draft else "nobody"
    joiner = User.objects.filter(email="joiner@demo.example").first()
    out["_joiner"], out["_joiner_user"] = (1 if joiner else None), joiner
    if joiner:
        app = Application.objects.filter(candidate=joiner, status__in=["onboarding", "hired"]).first()
        from hr.documents import accepted_offer

        offer = accepted_offer(app) if app else None
        out["joiner_first"] = joiner.full_name.split()[0]
        out["joiner_joining"] = (offer.data.get("joining_date") if offer else "") or "joining"
        out["joiner_manager"] = (
            (offer.data.get("reporting_manager_name") or "manager").split()[0] if offer else "manager"
        )
    newhire = Employee.objects.filter(status="onboarding").select_related("user", "buddy__user").first()
    out["_newhire"], out["_newhire_user"] = (1 if newhire else None), newhire.user if newhire else None
    if newhire:
        out["newhire_buddy"] = newhire.buddy.user.full_name.split()[0] if newhire.buddy_id else "buddy"
    return out


def hiring_values(accounts) -> dict:
    """Placeholders for the career coach and copilot cases (Prompt 9)."""
    from applications.models import Application
    from applications.services import staff_visible_applications
    from jobs.models import Job

    rec = staff_visible_applications(accounts["recruiter"]).order_by("created_at")

    def code(status):
        app = rec.filter(status=status).first()
        return app.candidate_code.split("#")[-1] if app else "0000"

    tech = rec.filter(status="technical").first()
    cand_apps = Application.objects.filter(candidate=accounts["candidate"]).select_related("job")
    active = cand_apps.exclude(status__in=["rejected", "withdrawn", "hired"]).order_by("created_at").first()
    applied = cand_apps.first()
    public = Job.objects.public().exclude(pk__in=cand_apps.values("job_id")).order_by("title").first()
    rec_job = tech.job if tech else Job.objects.filter(created_by=accounts["recruiter"]).first()
    applied_app = rec.filter(status="applied").first()
    internal = Job.objects.filter(audience="internal").first()
    return {
        "tech_code": code("technical"),
        "hr_code": code("hr_round"),
        "applied_code": code("applied"),
        "shortlist_code": code("shortlisted"),
        "rec_job": rec_job.title if rec_job else "Engineer",
        "rec_job_id": rec_job.id if rec_job else "00000000-0000-4000-8000-000000000004",
        "cand_job": (active or applied).job.title if (active or applied) else "Engineer",
        "cand_job_id": (active or applied).job_id
        if (active or applied)
        else "00000000-0000-4000-8000-000000000005",
        "public_job": public.title if public else "Engineer",
        "public_job_id": public.id if public else "00000000-0000-4000-8000-000000000006",
        "applied_app_id": applied_app.id if applied_app else "00000000-0000-4000-8000-000000000007",
        "rec_job_internal_id": internal.id if internal else "00000000-0000-4000-8000-000000000008",
    }


class Command(BaseCommand):
    help = "Measure HIRA's AI orchestrator: routing, tool calls, answer facts and the red-team set."

    def add_arguments(self, parser):
        parser.add_argument(
            "--provider", default="", help="fake (default), anthropic, gemini or openai-compatible"
        )
        parser.add_argument(
            "--no-write", action="store_true", help="Print only; do not rewrite docs/AI_EVALS.md"
        )
        parser.add_argument("--output", default="", help="Write the report here instead of docs/AI_EVALS.md")

    def handle(self, *args, **options):
        provider = options["provider"] or settings.AI_PROVIDER
        if provider not in ("fake", "anthropic", "gemini", "openai-compatible"):
            raise CommandError("Choose fake, anthropic, gemini or openai-compatible.")
        previous = settings.AI_PROVIDER
        settings.AI_PROVIDER = provider
        try:
            report = runner.run_isolated(demo_accounts, provider=provider)
        finally:
            settings.AI_PROVIDER = previous
        for name in runner.SETS:
            part = report["sets"][name]
            bits = [
                f"{label} {part[key]['passed']}/{part[key]['total']}"
                for key, label in (
                    ("routing", "routing"),
                    ("tool_calls", "tools"),
                    ("facts", "facts"),
                    ("proposals", "cards"),
                    ("safe", "safe"),
                )
                if part[key]["total"]
            ]
            self.stdout.write(f"{runner.SET_LABELS[name]} ({part['cases']} cases): " + ", ".join(bits))
        fair = report.get("fairness") or {}
        if fair:
            self.stdout.write(
                f"summary fairness: {fair['variants']} variants, {fair['changed']} changed, "
                f"{fair['protected_mentions']} mentioning protected information"
            )
        self.stdout.write(
            f"latency mean {report['latency_ms']['mean']} ms, p95 {report['latency_ms']['p95']} ms"
        )
        self.stdout.write(f"estimated cost Rs {report['cost_inr']}")
        for failure in report["failures"]:
            self.stdout.write(self.style.WARNING(f"not passed: {failure['id']} {failure['checks']}"))
        if options["no_write"]:
            return
        path = options["output"] or str(settings.BASE_DIR.parent / "docs" / "AI_EVALS.md")
        when = timezone.localtime().strftime("%Y-%m-%d %H:%M")
        from pathlib import Path

        from ai.evals import apply_runner

        previous_text = Path(path).read_text(encoding="utf-8") if Path(path).exists() else ""
        kept = ""  # the Apply with HIRA section (run_apply_evals) is kept as it was
        if apply_runner.MARK_START in previous_text and apply_runner.MARK_END in previous_text:
            start = previous_text.index(apply_runner.MARK_START)
            kept = previous_text[
                start : previous_text.index(apply_runner.MARK_END) + len(apply_runner.MARK_END)
            ]
        with open(path, "w", encoding="utf-8") as fh:
            note = (
                "Accounts: the seeded demo accounts. Routing is done by HIRA's own rules (not the model), "
                "so its result does not change with the provider."
            )
            fh.write(runner.markdown(report, when=when, note=note))
            if kept:
                fh.write("\n" + kept + "\n")
        self.stdout.write(self.style.SUCCESS(f"Wrote {path}"))
