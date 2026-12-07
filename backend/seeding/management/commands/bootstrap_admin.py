"""Create the application admin, or make an existing account the admin.

    python manage.py bootstrap_admin --email you@gmail.com [--name "Your Name"]

The password is asked for only with a hidden prompt (typed twice) and checked against the same
password rules as everywhere else (AUTH_PASSWORD_VALIDATORS). There is deliberately no --password
option and no environment variable: a password on a command line or in a file ends up in shell
history, process lists and backups. The command needs a real terminal; it refuses to run without one.

If the email already has an account, the command shows its current role and asks before upgrading
it to admin (the account keeps its history). It then asks whether to set a new password.
Every change is written to the audit log ("admin.bootstrap"), without the password.

Production (Neon): run it on your own machine with DATABASE_URL pointing at the production database
(docs/DEPLOY.md).
"""

import getpass
import sys

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from accounts.models import Role, User
from accounts.services import create_user, revoke_sessions
from core.audit import audit

ATTEMPTS = 3


class Command(BaseCommand):
    help = "Create the application admin or upgrade an existing account to admin (hidden password prompt)."

    # Read through these so tests can stand in for the terminal.
    getpass = staticmethod(getpass.getpass)
    input = staticmethod(input)

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True, help="The admin's email address.")
        parser.add_argument("--name", default="", help="Full name (asked for when creating, if missing).")

    def interactive(self) -> bool:
        return sys.stdin is not None and sys.stdin.isatty()

    def ask_yes(self, question: str) -> bool:
        return self.input(f"{question} [y/N]: ").strip().lower() in ("y", "yes")

    def ask_password(self, user: User) -> str:
        for _ in range(ATTEMPTS):
            first = self.getpass("Password (hidden): ")
            second = self.getpass("Password again: ")
            if first != second:
                self.stderr.write("The two passwords are different. Try again.")
                continue
            try:
                validate_password(first, user=user)
            except ValidationError as exc:
                for message in exc.messages:
                    self.stderr.write(message)
                continue
            return first
        raise CommandError("No valid password after 3 tries. Nothing was changed.")

    def handle(self, *args, **options):
        email = (options["email"] or "").strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError("That is not a valid email address.") from None
        if not self.interactive():
            raise CommandError(
                "Run this in a terminal: the password is asked for with a hidden prompt and is never "
                "accepted as an argument or an environment variable."
            )

        existing = User.objects.filter(email__iexact=email).first()
        if existing is None:
            name = (options["name"] or "").strip() or self.input("Full name: ").strip()
            if not name:
                raise CommandError("A full name is needed for a new account.")
            password = self.ask_password(User(email=email, full_name=name))
            with transaction.atomic():
                user = create_user(email=email, full_name=name, role=Role.ADMIN, password=password)
                audit(None, "admin.bootstrap", target=user, created=True, previous_role="")
            self.stdout.write(self.style.SUCCESS(f"Admin account created for {email}. Sign in at /login."))
            return

        user = existing
        if user.role == Role.ADMIN and user.is_active:
            self.stdout.write(f"{email} is already an admin.")
            if not self.ask_yes("Set a new password for it?"):
                self.stdout.write("Nothing was changed.")
                return
            password = self.ask_password(user)
            with transaction.atomic():
                user.set_password(password)
                user.save(update_fields=["password"])
                revoke_sessions(user)
                audit(
                    None,
                    "admin.bootstrap",
                    target=user,
                    created=False,
                    previous_role=Role.ADMIN,
                    new_password=True,
                )
            self.stdout.write(self.style.SUCCESS("Password changed."))
            return

        state = "" if user.is_active else ", deactivated"
        self.stdout.write(f"{email} already has an account (role: {user.get_role_display()}{state}).")
        if not self.ask_yes("Make this account the application admin?"):
            self.stdout.write("Nothing was changed.")
            return
        new_password = self.ask_yes("Also set a new password?")
        password = self.ask_password(user) if new_password else None
        previous = user.role
        with transaction.atomic():
            user.role = Role.ADMIN
            user.is_active = True
            fields = ["role", "is_active"]
            if password:
                user.set_password(password)
                fields.append("password")
            user.save(update_fields=fields)
            revoke_sessions(user)  # signed-in sessions carry the old role
            audit(
                None,
                "admin.bootstrap",
                target=user,
                created=False,
                previous_role=previous,
                new_password=bool(password),
            )
        self.stdout.write(
            self.style.SUCCESS(f"{email} is now the admin (was {previous}). Sign in at /login.")
        )
