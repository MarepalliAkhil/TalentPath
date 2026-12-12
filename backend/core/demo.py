"""Demo mode (week 4A). Off by default (`DEMO_MODE=false`).

When it is on:
- the login page offers "Try as …" buttons that sign in to the seeded demo accounts;
- every page shows "Demo data, resets nightly";
- demo accounts (the seeded *.example addresses) cannot change their password, invite or
  edit staff, move applications in bulk or delete records;
- uploads are limited in size and count for everyone;
- the nightly job rebuilds the demo data (seed --reset), touching only demo records.
"""

from io import StringIO

from django.conf import settings
from django.core.management import call_command
from rest_framework.exceptions import PermissionDenied, ValidationError

# The seed creates staff at demo.example and synthetic candidates at candidates.example.
DEMO_DOMAINS = ("@demo.example", "@candidates.example")
DEMO_SUFFIX = ".example"  # what seed --reset removes (see seeding)
DEMO_UPLOAD_MAX_BYTES = 1024 * 1024  # the shared demo accounts only (D-169)

# (role, button label, email) — the six seeded logins.
DEMO_ACCOUNTS = [
    ("candidate", "Candidate", "candidate@demo.example"),
    ("recruiter", "Recruiter", "recruiter@demo.example"),
    ("manager", "Manager", "manager@demo.example"),
    ("employee", "Employee", "employee@demo.example"),
    ("hr", "HR", "hr@demo.example"),
    ("admin", "Admin", "admin@demo.example"),
]


def demo_mode() -> bool:
    return bool(getattr(settings, "DEMO_MODE", False))


def demo_login_enabled() -> bool:
    """One-click demo sign-in: DEMO_LOGIN_ENABLED, only in demo mode (where the demo restrictions apply)."""
    return demo_mode() and bool(getattr(settings, "DEMO_LOGIN_ENABLED", False))


DEMO_ROLES = tuple(r for r, _, _ in DEMO_ACCOUNTS)


def is_demo_email(email: str) -> bool:
    return (email or "").lower().endswith(DEMO_DOMAINS)


def is_demo_account(user) -> bool:
    return (
        demo_mode() and bool(user and getattr(user, "is_authenticated", False)) and is_demo_email(user.email)
    )


def deny_demo(user, what: str) -> None:
    """Raise 403 when a demo account tries something that would spoil the demo for others."""
    if is_demo_account(user):
        raise PermissionDenied(f"Demo accounts cannot {what}. Everything resets nightly.")


def check_demo_upload(user, size: int, field: str = "resume") -> None:
    """D-169: no limit on how many files anyone uploads. In demo mode the shared demo accounts (which public
    visitors use and which reset nightly) keep a 1 MB size cap; every other account has the normal limits
    of each upload (5 MB for documents)."""
    if not demo_mode() or user is None or not is_demo_email(getattr(user, "email", "")):
        return
    if size > DEMO_UPLOAD_MAX_BYTES:
        raise ValidationError({field: "In the shared demo accounts, files must be 1 MB or smaller."})


def missing_demo_roles() -> list[str]:
    """Demo roles whose seeded account does not exist or is inactive (run seed_demo)."""
    from accounts.models import User

    present = set(
        User.objects.filter(email__in=[e for _, _, e in DEMO_ACCOUNTS], is_active=True).values_list(
            "email", flat=True
        )
    )
    return [r for r, _, e in DEMO_ACCOUNTS if e not in present]


def fast_track() -> bool:
    """Demo fast track (DEMO_FAST_TRACK, needs DEMO_MODE): skip the assignment and interview formalities."""
    return demo_mode() and bool(getattr(settings, "DEMO_FAST_TRACK", False))


def demo_config() -> dict:
    on = demo_mode()
    login = demo_login_enabled()
    # Prompt 1 (D-87): no banner anywhere; the "Try as" buttons live only on For recruiters.
    # D-161: the buttons show only when DEMO_LOGIN_ENABLED is on; `ready` is false until seed_demo has run.
    missing = set(missing_demo_roles()) if login else set()
    return {
        "demo_mode": on,
        "demo_login": login,
        "accounts": [{"role": r, "label": label, "ready": r not in missing} for r, label, _ in DEMO_ACCOUNTS]
        if login
        else [],
        "upload_limit_bytes": DEMO_UPLOAD_MAX_BYTES if on else None,
        "fast_track": fast_track(),
    }


def demo_account_for(role: str):
    """The seeded account for a demo role, or None. Only the six fixed demo addresses can ever come back:
    the role picks from DEMO_ACCOUNTS, nothing the caller sends is used as an email, and the address must be
    on a demo domain."""
    from accounts.models import User

    email = next((e for r, _, e in DEMO_ACCOUNTS if r == role), None)
    if email is None or not is_demo_email(email):
        return None
    user = User.objects.filter(email=email, is_active=True).first()
    if user is None or not is_demo_email(user.email) or user.role != role:
        return None
    return user


def reset_demo_data(now=None) -> dict:
    """Rebuild the demo data from scratch. Only *.example users, their jobs and the records that
    hang off them are removed (see `seed --reset`); every other account and its data stay."""
    from core.audit import audit

    if not demo_mode():
        return {"skipped": True}
    # seed_demo: the same `seed --reset`, plus the last gaps (demo data prompt), all in one transaction
    # that is rolled back if a real account or anything it owns would change (seeding/demo_safety.py).
    call_command("seed_demo", reset=True, stdout=StringIO())
    from accounts.models import User

    demo_users = User.objects.filter(email__endswith=DEMO_SUFFIX).count()
    audit(None, "demo.reset", demo_users=demo_users)
    return {"skipped": False, "demo_users": demo_users}


# ---------------------------------------------------------------- background reset (week 4B)
_reset_lock = __import__("threading").Lock()
# The latest background reset in this server process, for the admin's Demo data box.
_last_reset: dict = {"state": "idle", "started_at": None, "finished_at": None, "message": ""}


def last_reset() -> dict:
    return dict(_last_reset, state="running" if _reset_lock.locked() else _last_reset["state"])


def start_demo_reset_in_background() -> str:
    """Start the demo reset in a background thread and return at once.

    cron-job.org gives up after 30 seconds and a full reseed on the free tier can take longer,
    so the nightly endpoint answers immediately ("started") while the single Daphne process
    finishes the work. A lock stops two resets from overlapping ("running").
    """
    import threading

    from django.db import connection

    if not demo_mode():
        return "skipped"
    if not _reset_lock.acquire(blocking=False):
        return "running"

    def work():
        from django.utils import timezone

        started = timezone.now().isoformat()
        _last_reset.update(state="running", started_at=started, finished_at=None, message="")
        try:
            reset_demo_data()
            _last_reset.update(state="done", message="Demo data rebuilt.")
        except Exception as exc:  # reported in the admin's Demo data box; the transaction was rolled back
            _last_reset.update(state="failed", message=str(exc)[:500] or exc.__class__.__name__)
        finally:
            _last_reset["finished_at"] = timezone.now().isoformat()
            connection.close()
            _reset_lock.release()

    threading.Thread(target=work, name="demo-reset", daemon=True).start()
    return "started"
