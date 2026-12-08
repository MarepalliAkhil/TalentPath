"""python manage.py run_apply_evals [--no-write] [--output path]

Runs the Apply with HIRA conversations (backend/ai/evals/apply.json) twice, with the model off (rules) and
on (the fake provider with scripted structured output), as fresh candidates on a fresh job inside a
transaction that is rolled back. Writes only its own section of docs/AI_EVALS.md (D-150).
"""

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from ai.evals import apply_runner


class Command(BaseCommand):
    help = "Run the Apply with HIRA conversation evals and update their section of docs/AI_EVALS.md."

    def add_arguments(self, parser):
        parser.add_argument("--no-write", action="store_true")
        parser.add_argument("--output", default="")

    def handle(self, *args, **options):
        previous = settings.AI_PROVIDER
        settings.AI_PROVIDER = "fake"  # scripted structured output: never a real provider here
        try:
            report = apply_runner.run_isolated()
        finally:
            settings.AI_PROVIDER = previous
        for mode, part in report["modes"].items():
            checks = ", ".join(
                f"{k} {v['passed']}/{v['total']}" for k, v in part["checks"].items() if v["total"]
            )
            self.stdout.write(
                f"{mode}: {part['passed']}/{part['conversations']} conversations passed ({checks}); "
                f"mean turns {part['turns_mean']}, model calls {part['model_calls']}"
            )
        for failure in report["failures"]:
            self.stdout.write(self.style.WARNING(f"not passed: {failure['id']} ({failure['mode']})"))
        if options["no_write"]:
            return
        path = options["output"] or str(settings.BASE_DIR.parent / "docs" / "AI_EVALS.md")
        when = timezone.localtime().strftime("%Y-%m-%d %H:%M")
        apply_runner.write_section(path, apply_runner.markdown(report, when=when))
        self.stdout.write(self.style.SUCCESS(f"Updated the Apply with HIRA section of {path}"))
