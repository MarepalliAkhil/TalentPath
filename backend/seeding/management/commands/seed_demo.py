"""python manage.py seed_demo [--reset] [--status]

Complete, safe demo data for every operation (docs/DEMO_GUIDE.md).

    seed_demo            add whatever demo data is missing (safe to run again: nothing is duplicated)
    seed_demo --reset    remove the demo data and build it again
    seed_demo --status   only print what demo data exists, per area, and what is missing

Safety: demo data belongs to the reserved *.example demo accounts (seeding/demo_safety.py). The whole run
is one database transaction with a fingerprint of every real account and the rows tied to it taken
before and after. If a single real row would be deleted or changed, the run stops, everything is rolled
back and the command says why. Real accounts (for example your own admin) are never touched.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Seed complete, demo-tagged data (idempotent). --reset rebuilds it; --status only reports."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Remove the demo data, then build it again.")
        parser.add_argument("--status", action="store_true", help="Only report what demo data exists.")

    def handle(self, *args, **options):
        from django.db import connection

        from seeding.demo_safety import DemoResetRefused, _differences, real_fingerprint, real_users

        name = connection.settings_dict.get("NAME")
        self.stdout.write(f"Database: {name}")
        if options["status"]:
            self.report()
            return
        real = real_users().count()
        self.stdout.write(f"Real (non-demo) accounts in this database: {real}. They will not be touched.")
        try:
            with transaction.atomic():
                before = real_fingerprint()
                call_command("seed", reset=options["reset"], stdout=self.stdout)
                from seeding.complete import complete_demo

                self.stdout.write(f"Demo completion: {complete_demo()}")
                problems = _differences(before, real_fingerprint())
                if problems:
                    raise DemoResetRefused("Stopped, nothing was changed: " + "; ".join(problems) + ".")
        except DemoResetRefused as exc:
            raise CommandError(str(exc)) from exc
        self.report()

    def report(self):
        from seeding.demo_status import demo_status

        status = demo_status()
        for row in status["rows"]:
            mark = "ok " if row["ok"] else "MISSING"
            self.stdout.write(f"  {mark:7} {row['label']}: {row['count']} (plan: at least {row['minimum']})")
        if status["missing_stages"]:
            self.stdout.write(f"  Stages without an application: {', '.join(status['missing_stages'])}")
        if status["complete"]:
            self.stdout.write(self.style.SUCCESS("Demo data is complete."))
        else:
            self.stdout.write(
                self.style.WARNING("Some demo data is missing: run `python manage.py seed_demo`.")
            )
