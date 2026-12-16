"""D-175: pairing codes and device tokens.

- A pairing code is 6 digits, valid for 5 minutes, single use. Making one cancels the person's
  earlier unused codes; at most PAIR_CODES_PER_HOUR codes an hour per person.
- Exchanging a code gives a device token: 32 random bytes, prefixed "tpx_", shown once and stored
  as a keyed SHA-256 hash. It expires after 90 days and can be revoked from the profile or by the
  extension's Sign out. Candidates cannot pair.
- Wrong codes: at most 5 per network address in 5 minutes (then that address waits), and across
  everyone a pause after FAILED_LIMIT, so a six-digit code cannot be guessed by spreading attempts.
- A token is renewed (a new value, another 90 days) by the extension before it expires; the old
  value stops working at once. Revoking signs the extension out on its next request.
- Pairing emails the person "A browser extension was connected to your account" with a revoke link.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError

from accounts.models import Role
from core.audit import audit

from .models import DeviceToken, PairingCode, Scope

CODE_MINUTES = 5
TOKEN_DAYS = 90
PAIR_CODES_PER_HOUR = 5
MAX_DEVICES = 10
FAILED_WINDOW_SECONDS = 300
FAILED_LIMIT = 30
TOKEN_PREFIX = "tpx_"
STAFF_ROLES = (Role.RECRUITER, Role.MANAGER, Role.EMPLOYEE, Role.HR, Role.ADMIN)
ATTEMPTS_PER_ADDRESS = 5
RENEW_WITHIN_DAYS = 14
DEFAULT_SCOPES = [Scope.NOTIFICATIONS.value, Scope.ACTIONS.value, Scope.MESSAGES.value]
LEAD_ROLES = (Role.RECRUITER, Role.HR)
_FAILED_KEY = "ext:pair:failed"


def scopes_for(user) -> list[str]:
    """Sourcing leads only for the roles that keep them (recruiters and HR)."""
    return [*DEFAULT_SCOPES, Scope.LEADS.value] if user.role in LEAD_ROLES else list(DEFAULT_SCOPES)


def browser_name(user_agent: str) -> str:
    """'Edge 131 on Windows': approximate, from the user agent; nothing else is kept."""
    import re

    ua = user_agent or ""
    match = re.search(r"Edg/(\d+)", ua)
    name = f"Edge {match.group(1)}" if match else ""
    if not name:
        match = re.search(r"(?:Chrome|Chromium)/(\d+)", ua)
        name = f"Chrome {match.group(1)}" if match else "A browser"
    systems = (("Windows", "Windows"), ("Mac OS", "macOS"), ("CrOS", "ChromeOS"), ("Linux", "Linux"))
    system = next((label for key, label in systems if key in ua), "")
    return f"{name} on {system}" if system else name


def _key() -> bytes:
    return hashlib.sha256(f"talentpath-extension:{settings.SECRET_KEY}".encode()).digest()


def digest(value: str) -> str:
    """Keyed hash of a code or token (never stored or logged in the clear)."""
    return hmac.new(_key(), value.encode(), hashlib.sha256).hexdigest()


def can_pair(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and user.role in STAFF_ROLES)


# ---------------------------------------------------------------- pairing codes
def new_code(user, request=None) -> tuple[str, PairingCode]:
    if not can_pair(user):
        raise PermissionDenied("Only staff and employee accounts can connect the browser extension.")
    now = timezone.now()
    if (
        PairingCode.objects.filter(user=user, created_at__gte=now - timedelta(hours=1)).count()
        >= PAIR_CODES_PER_HOUR
    ):
        raise Throttled(detail="Too many pairing codes this hour. Try again later.")
    with transaction.atomic():
        PairingCode.objects.filter(user=user, used_at__isnull=True, expires_at__gt=now).update(expires_at=now)
        while True:
            code = f"{secrets.randbelow(1_000_000):06d}"
            hashed = digest(code)
            if not PairingCode.objects.filter(
                code_hash=hashed, used_at__isnull=True, expires_at__gt=now
            ).exists():
                break
        row = PairingCode.objects.create(
            user=user, code_hash=hashed, expires_at=now + timedelta(minutes=CODE_MINUTES)
        )
    audit(request, "ext.pair_code", actor=user, target=row)
    return code, row


def _address(request) -> str:
    from core.audit import client_ip

    return client_ip(request) or "unknown"


def _bump(key: str) -> int:
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, FAILED_WINDOW_SECONDS)
        return 1


def _note_failure(request) -> None:
    _bump(_FAILED_KEY)
    _bump(f"ext:pair:ip:{_address(request)}")


def exchange(code: str, name: str, request=None) -> tuple[str, DeviceToken]:
    """The extension's half of pairing: a valid code becomes a device token (shown once)."""
    if (cache.get(_FAILED_KEY) or 0) >= FAILED_LIMIT:
        raise Throttled(detail="Pairing is paused for a few minutes. Try again soon.")
    if (cache.get(f"ext:pair:ip:{_address(request)}") or 0) >= ATTEMPTS_PER_ADDRESS:
        raise Throttled(detail="Too many wrong codes. Wait 5 minutes, then make a new code on your profile.")
    code = (code or "").strip()
    name = " ".join((name or "").split())[:80] or "Browser extension"
    if not (len(code) == 6 and code.isdigit()):
        _note_failure(request)
        raise ValidationError({"code": "Enter the 6-digit code from your TalentPath profile."})
    now = timezone.now()
    with transaction.atomic():
        row = (
            PairingCode.objects.select_for_update()
            .select_related("user")
            .filter(code_hash=digest(code), used_at__isnull=True, expires_at__gt=now)
            .first()
        )
        if row is None:
            _note_failure(request)
            raise ValidationError(
                {"code": "That code is wrong, used or expired. Make a new one on your profile."}
            )
        row.used_at = now
        row.save(update_fields=["used_at"])
        user = row.user
        if not can_pair(user):
            raise PermissionDenied("Only staff and employee accounts can connect the browser extension.")
        if active_tokens(user).count() >= MAX_DEVICES:
            raise ValidationError(
                {"code": f"You already have {MAX_DEVICES} connected devices. Revoke one first."}
            )
        raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
        token = DeviceToken.objects.create(
            user=user,
            name=name,
            token_hash=digest(raw),
            prefix=raw[:8],
            scopes=scopes_for(user),
            browser=browser_name(request.META.get("HTTP_USER_AGENT", "") if request is not None else ""),
            expires_at=now + timedelta(days=TOKEN_DAYS),
        )
    audit(request, "ext.paired", actor=user, target=token, scopes=token.scopes)
    _connected_notice(user, token)
    return raw, token


def _connected_notice(user, token) -> None:
    """Account email (always sent): a browser was connected; revoke it if it was not you."""
    from notifications.services import notify

    notify(
        user,
        kind="extension_connected",
        title="A browser extension was connected to your account",
        body=(
            f"{token.name} ({token.browser or 'a browser'}) was connected to your TalentPath account. "
            "If this was not you, revoke it now on your profile under Connected devices, then change "
            "your password."
        ),
        link="/profile#connected-devices",
    )


def renew_due(token: DeviceToken, now) -> bool:
    return token.expires_at - now < timedelta(days=RENEW_WITHIN_DAYS)


def renew(token: DeviceToken, request=None) -> str:
    """A new token value and another 90 days; the old value stops working at once."""
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = timezone.now()
    token.token_hash = digest(raw)
    token.prefix = raw[:8]
    token.expires_at = now + timedelta(days=TOKEN_DAYS)
    token.renewed_at = now
    token.save(update_fields=["token_hash", "prefix", "expires_at", "renewed_at"])
    audit(request, "ext.renewed", actor=token.user, target=token)
    return raw


# ---------------------------------------------------------------- device tokens
def active_tokens(user):
    return DeviceToken.objects.filter(user=user, revoked_at__isnull=True, expires_at__gt=timezone.now())


def find(raw: str) -> DeviceToken | None:
    if not raw.startswith(TOKEN_PREFIX) or len(raw) > 100:
        return None
    return (
        DeviceToken.objects.select_related("user")
        .filter(token_hash=digest(raw), revoked_at__isnull=True, expires_at__gt=timezone.now())
        .first()
    )


def touch(token: DeviceToken, request=None) -> None:
    """Record use: last-used time at most once a minute, an audit entry at most once an hour."""
    now = timezone.now()
    fields = {}
    if token.last_used_at is None or now - token.last_used_at > timedelta(minutes=1):
        fields["last_used_at"] = now
    if token.last_audit_at is None or now - token.last_audit_at > timedelta(hours=1):
        fields["last_audit_at"] = now
        audit(request, "ext.token_used", actor=token.user, target=token)
    seen = browser_name(request.META.get("HTTP_USER_AGENT", "")) if request is not None else ""
    if seen and seen != "A browser" and seen != token.browser:
        fields["browser"] = seen
    if fields:
        DeviceToken.objects.filter(pk=token.pk).update(**fields)
        for key, value in fields.items():
            setattr(token, key, value)


def revoke(token: DeviceToken, actor, request=None, *, via: str = "profile") -> None:
    if token.revoked_at is None:
        token.revoked_at = timezone.now()
        token.save(update_fields=["revoked_at"])
        audit(request, "ext.revoked", actor=actor, target=token, via=via)


def device_dict(token: DeviceToken) -> dict:
    now = timezone.now()
    return {
        "id": str(token.id),
        "name": token.name,
        "prefix": token.prefix,
        "scopes": token.scopes,
        "scope_labels": [Scope(s).label for s in token.scopes if s in Scope.values],
        "browser": token.browser,
        "created_at": token.created_at.isoformat(),
        "renewed_at": token.renewed_at.isoformat() if token.renewed_at else None,
        "expires_at": token.expires_at.isoformat(),
        "renew_due": token.expires_at - now < timedelta(days=RENEW_WITHIN_DAYS),
        "last_used_at": token.last_used_at.isoformat() if token.last_used_at else None,
        "revoked_at": token.revoked_at.isoformat() if token.revoked_at else None,
        "active": token.revoked_at is None and token.expires_at > now,
    }
