"""Single-use password links (Prompt 5).

`issue()` makes a random token, stores only its SHA-256 and returns the link. A newer link
replaces the older unused ones of the same purpose. `check()` tells apart a valid link from
an expired, used or tampered one, so the page can say which and offer a new link.
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from .models import PasswordToken, TokenPurpose, User

OK, EXPIRED, USED, INVALID = "ok", "expired", "used", "invalid"
MESSAGES = {
    EXPIRED: "This link has expired. Links work for 30 minutes.",
    USED: "This link has already been used.",
    INVALID: "This link is not valid.",
}


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def lifetime(purpose: str) -> timedelta:
    minutes = (
        settings.STAFF_INVITE_MINUTES if purpose == TokenPurpose.INVITE else settings.PASSWORD_RESET_MINUTES
    )
    return timedelta(minutes=minutes)


def issue(user: User, purpose: str = TokenPurpose.RESET) -> str:
    """A new single-use link for `user`. Older unused links of the same purpose stop working."""
    now = timezone.now()
    PasswordToken.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=now)
    raw = secrets.token_urlsafe(32)
    PasswordToken.objects.create(
        user=user, purpose=purpose, token_hash=digest(raw), expires_at=now + lifetime(purpose)
    )
    uid = urlsafe_base64_encode(force_bytes(str(user.pk)))
    return f"{settings.SITE_URL}/reset-password?uid={uid}&token={raw}"


def check(uid: str, raw: str) -> tuple[str, PasswordToken | None]:
    """(OK, token) for a usable link; otherwise (EXPIRED | USED | INVALID, None)."""
    try:
        user_id = force_str(urlsafe_base64_decode(uid or ""))
    except (ValueError, TypeError):
        return INVALID, None
    token = (
        PasswordToken.objects.select_related("user").filter(token_hash=digest(raw or "")).first()
        if raw
        else None
    )
    if token is None or str(token.user_id) != user_id or not token.user.is_active:
        return INVALID, None
    if token.used_at is not None:
        return USED, None
    if token.expires_at <= timezone.now():
        return EXPIRED, None
    return OK, token


def use(token: PasswordToken) -> None:
    """Mark this link used, and every other open link of the person with it."""
    PasswordToken.objects.filter(user_id=token.user_id, used_at__isnull=True).update(used_at=timezone.now())
