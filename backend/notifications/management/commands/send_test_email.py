"""python manage.py send_test_email --to you@gmail.com

Sends one branded test email straight away through the configured provider (EMAIL_PROVIDER)
and prints the result. Errors are printed without credentials (Prompt 5). The usual safety
rails still apply: reserved demo domains and EMAIL_ALLOWLIST keep it in the outbox, and the
rate limits and daily cap keep it queued.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from core.brand import get_brand
from notifications import delivery
from notifications.models import EmailOutbox, EmailStatus
from notifications.services import queue_email


class Command(BaseCommand):
    help = "Send one branded test email with the configured provider and print the result."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="The address to send the test email to.")

    def handle(self, *args, **options):
        to = (options["to"] or "").strip()
        try:
            validate_email(to)
        except ValidationError:
            raise CommandError("That is not a valid email address.") from None
        try:
            name = delivery.provider()
        except delivery.EmailConfigError as exc:
            raise CommandError(delivery.scrub(str(exc))) from None
        report = delivery.config_report()
        lines = [
            "backend\\.env: "
            + ("loaded" if report["env_file_loaded"] else "not found (using the environment only)"),
            f"EMAIL_PROVIDER: {report['provider']}",
        ]
        if report["provider"] == "smtp":
            lines += [
                f"EMAIL_HOST_USER: {report['host_user']}",
                f"EMAIL_HOST_PASSWORD: {report['host_password']}",
                f"Server: {report['host']}:{report['port']} (TLS {'on' if report['tls'] else 'off'})",
                f"Sender is the Gmail account: {'yes' if report['from_matches_account'] else 'no'}",
            ]
        elif report["provider"] == "api":
            lines += [f"EMAIL_API_PROVIDER: {report['api_provider']}", f"EMAIL_API_KEY: {report['api_key']}"]
        lines.append(f"EMAIL_ALLOWLIST: {report['allowlist_count'] or 'not set (every real address)'}")
        for line in lines:
            self.stdout.write(line)
        for warning in report["warnings"]:
            self.stdout.write(self.style.WARNING(warning))
        product = get_brand()["name"]
        email = queue_email(
            to_email=to,
            kind="test_email",
            subject=f"{product} test email",
            body=(
                f"Hello,\n\nThis is a test email from {product}. If you can read it, email delivery "
                f"works.\n\n{settings.SITE_URL}/"
            ),
            bell=False,
            schedule_send=False,
        )
        self.stdout.write(
            f"Provider: {name}. From: {settings.DEFAULT_FROM_EMAIL}. Reply-To: {delivery.reply_to()}. "
            f"To: {delivery.mask(to)}."
        )
        try:
            delivery.deliver(email.pk)
        except Exception as exc:  # anything unexpected: print it without secrets
            raise CommandError(f"Not sent: {delivery.scrub(f'{type(exc).__name__}: {exc}')}") from None
        email = EmailOutbox.objects.get(pk=email.pk)
        if email.status == EmailStatus.SENT and name == "console":
            self.stdout.write(
                self.style.WARNING(
                    "EMAIL_PROVIDER is console: the email is in the outbox (Email log) but nothing left "
                    "this machine. Set EMAIL_PROVIDER=smtp in backend\\.env to send for real."
                )
            )
        elif email.status == EmailStatus.SENT:
            self.stdout.write(self.style.SUCCESS(f"Sent through {name}. Check the inbox (and spam) of {to}."))
        elif email.status == EmailStatus.HELD:
            raise CommandError(f"Not sent: {email.hold_reason}.")
        elif email.status == EmailStatus.QUEUED and email.hold_reason:
            raise CommandError(f"Not sent yet: {email.hold_reason}. It stays queued.")
        else:
            raise CommandError(f"Not sent: {email.last_error or 'the provider refused it'}.")
