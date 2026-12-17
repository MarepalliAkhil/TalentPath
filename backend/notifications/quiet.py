"""D-178: quiet hours and the Morning summary.

Each person's settings live on their notification preferences (Profile.notification_prefs), so the
website bell, non-essential emails and the browser extension all follow the same rules:

- quiet_enabled (D-182: default OFF; the person switches it on), quiet_start "21:00", quiet_end
  "08:00", in time_zone (default
  Asia/Kolkata). During quiet hours a non-essential bell notification is held (it appears when quiet
  hours end, or when the person presses "Show now") and a non-essential email waits until the end.
- digest_time "08:30": once a day, if anything was held overnight, one "Morning summary" notification
  lists how many of each type arrived.
- Essential items are never held: account emails, interview invitations and reminders (an interview
  within 24 hours), offers and offer deadlines (notifications.services.ESSENTIAL_KINDS).
- QUIET_HOURS_ENABLED=false (setting) turns holding off everywhere (automated tests use it).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from django.conf import settings
from django.utils import timezone

DEFAULTS = {
    # D-182: off until the person turns it on. On by default it silently held every evening
    # notification (bell, email, toast and extension) for people in India testing at night.
    "quiet_enabled": False,
    "quiet_start": "21:00",
    "quiet_end": "08:00",
    "digest_time": "08:30",
    "time_zone": "Asia/Kolkata",
}
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
# Desktop notification types the extension can switch on or off (also used to group them).
DESKTOP_TYPES = {
    "applications": "New applications and stage changes",
    "interviews": "Interviews and HR rounds",
    "messages": "Messages",
    "approvals": "Leave, attendance and document approvals",
    "onboarding": "Onboarding",
    "payroll": "Payslips and payroll",
    "system": "Account and system",
}
GROUP_LABELS = {
    "applications": ("new application", "new applications"),
    "interviews": ("interview update", "interview updates"),
    "messages": ("message", "messages"),
    "approvals": ("approval waiting", "approvals waiting"),
    "onboarding": ("onboarding update", "onboarding updates"),
    "payroll": ("payroll update", "payroll updates"),
    "system": ("other update", "other updates"),
}
_KIND_GROUP = {
    "new_application": "applications",
    "application_received": "applications",
    "application_status": "applications",
    "thread_message": "messages",
    "candidate_message": "messages",
    "recruiter_message": "messages",
    "leave_approval": "approvals",
    "regularisation": "approvals",
    "document_review": "approvals",
    "offer_approval": "approvals",
    "payslip_ready": "payroll",
    "payroll_submitted": "payroll",
    "payroll_returned": "payroll",
    "payroll_correction": "payroll",
    "pay_needed": "payroll",
}


def group_for(kind: str) -> str:
    """Which desktop notification type a notification belongs to."""
    if kind in _KIND_GROUP:
        return _KIND_GROUP[kind]
    if kind.startswith(("interview", "hr_round", "scorecard", "assignment")):
        return "interviews"
    if kind.startswith(("onboarding", "new_joiner", "buddy", "sent_to_hr", "ready_to_hire", "offer")):
        return "onboarding"
    if kind.startswith(("leave", "attendance")):
        return "approvals"
    return "system"


def is_valid_zone(name: str) -> bool:
    if not name or name not in _zones():
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


_ZONES: set[str] | None = None


def _zones() -> set[str]:
    global _ZONES
    if _ZONES is None:
        _ZONES = available_timezones()
    return _ZONES


def settings_for(user) -> dict:
    """The person's quiet-hours settings with defaults filled in."""
    from accounts.models import Profile

    prefs = Profile.objects.filter(user_id=user.pk).values_list("notification_prefs", flat=True).first() or {}
    return from_prefs(prefs)


def from_prefs(prefs: dict) -> dict:
    out = dict(DEFAULTS)
    for key in ("quiet_start", "quiet_end", "digest_time"):
        if isinstance(prefs.get(key), str) and HHMM.match(prefs[key]):
            out[key] = prefs[key]
    if isinstance(prefs.get("quiet_enabled"), bool):
        out["quiet_enabled"] = prefs["quiet_enabled"]
    if isinstance(prefs.get("time_zone"), str) and is_valid_zone(prefs["time_zone"]):
        out["time_zone"] = prefs["time_zone"]
    types = prefs.get("desktop_types") if isinstance(prefs.get("desktop_types"), dict) else {}
    out["desktop_types"] = {key: types.get(key, True) is not False for key in DESKTOP_TYPES}
    return out


def validate(data) -> dict:
    """The quiet-hours fields of a request, checked (raises a 400 with the field's problem)."""
    from rest_framework.exceptions import ValidationError

    if not isinstance(data, dict):
        raise ValidationError({"detail": "Send the settings as an object."})
    out: dict = {}
    if "quiet_enabled" in data:
        if not isinstance(data["quiet_enabled"], bool):
            raise ValidationError({"quiet_enabled": "Send true or false."})
        out["quiet_enabled"] = data["quiet_enabled"]
    for key in ("quiet_start", "quiet_end", "digest_time"):
        if key in data:
            if not isinstance(data[key], str) or not HHMM.match(data[key]):
                raise ValidationError({key: "Use a 24-hour time such as 21:00."})
            out[key] = data[key]
    if "time_zone" in data:
        if not isinstance(data["time_zone"], str) or not is_valid_zone(data["time_zone"]):
            raise ValidationError({"time_zone": "Choose a time zone such as Asia/Kolkata."})
        out["time_zone"] = data["time_zone"]
    if "desktop_types" in data:
        types = data["desktop_types"]
        if (
            not isinstance(types, dict)
            or set(types) - set(DESKTOP_TYPES)
            or not all(isinstance(v, bool) for v in types.values())
        ):
            raise ValidationError({"desktop_types": f"Use true or false for: {', '.join(DESKTOP_TYPES)}."})
        out["desktop_types"] = types
    return out


def _clock(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


def in_quiet_hours(conf: dict, now: datetime) -> bool:
    if not conf["quiet_enabled"]:
        return False
    start, end = _clock(conf["quiet_start"]), _clock(conf["quiet_end"])
    if start == end:
        return False
    local = now.astimezone(ZoneInfo(conf["time_zone"])).time()
    if start < end:
        return start <= local < end
    return local >= start or local < end  # across midnight (21:00 to 08:00)


def quiet_ends_at(conf: dict, now: datetime) -> datetime:
    """The next time quiet hours end (as an aware UTC time)."""
    zone = ZoneInfo(conf["time_zone"])
    local = now.astimezone(zone)
    end = _clock(conf["quiet_end"])
    candidate = datetime.combine(local.date(), end, tzinfo=zone)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), end, tzinfo=zone)
    return candidate.astimezone(UTC)


def is_essential(kind: str) -> bool:
    from .services import ESSENTIAL_KINDS
    from .templates import category_for

    return (
        kind in ESSENTIAL_KINDS
        or category_for(kind) == "account"
        or kind in ("morning_summary", "test_notification")
    )


def hold_until(user, kind: str, now: datetime | None = None, conf: dict | None = None) -> datetime | None:
    """When a notification or email for this person may appear, or None to deliver it now."""
    if user is None or not getattr(settings, "QUIET_HOURS_ENABLED", True) or is_essential(kind):
        return None
    now = now or timezone.now()
    conf = conf or settings_for(user)
    if not in_quiet_hours(conf, now):
        return None
    return quiet_ends_at(conf, now)


# ---------------------------------------------------------------- Morning summary
def summary_text(counts: dict[str, int]) -> str:
    parts = []
    for group in DESKTOP_TYPES:
        n = counts.get(group, 0)
        if n:
            one, many = GROUP_LABELS[group]
            parts.append(f"{n} {one if n == 1 else many}")
    return ", ".join(parts)


def digest_due(conf: dict, now: datetime) -> bool:
    zone = ZoneInfo(conf["time_zone"])
    local = now.astimezone(zone)
    return local.time() >= _clock(conf["digest_time"])


def send_digests(now: datetime | None = None, limit: int = 200) -> int:
    """Tick: one Morning summary per person whose held items are released and whose digest time has
    passed today. Each held item is counted once (digest_at)."""
    from .models import Notification
    from .services import bell

    now = now or timezone.now()
    pending = (
        Notification.objects.filter(held_until__isnull=False, digest_at__isnull=True, held_until__lte=now)
        .values_list("user_id", flat=True)
        .distinct()
    )
    from accounts.models import User

    sent = 0
    for user in User.objects.filter(pk__in=list(pending[:limit]), is_active=True):
        conf = settings_for(user)
        if not digest_due(conf, now):
            continue
        rows = list(
            Notification.objects.filter(
                user=user, held_until__isnull=False, digest_at__isnull=True, held_until__lte=now
            ).values_list("pk", "kind")
        )
        if not rows:
            continue
        counts: dict[str, int] = {}
        for _, kind in rows:
            group = group_for(kind)
            counts[group] = counts.get(group, 0) + 1
        Notification.objects.filter(pk__in=[pk for pk, _ in rows]).update(digest_at=now)
        bell(
            user,
            kind="morning_summary",
            title="Morning summary",
            body=f"While you were away: {summary_text(counts)}.",
            link="/notifications",
            now=now,
        )
        sent += 1
    return sent
