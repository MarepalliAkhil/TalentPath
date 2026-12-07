from django.conf import settings
from django.db import transaction
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from core.brand import get_brand
from core.crypto import blind_index
from notifications.services import queue_email

from . import tokens
from .models import Profile, Role, TokenPurpose, User


@transaction.atomic
def create_user(*, email: str, full_name: str, role: str = Role.CANDIDATE, password=None) -> User:
    user = User.objects.create_user(email=email, password=password, full_name=full_name.strip(), role=role)
    Profile.objects.create(user=user)
    return user


def set_phone(profile: Profile, phone: str) -> None:
    profile.phone = phone or ""
    profile.phone_bidx = blind_index(phone, "phone") if phone else ""


def reset_link(user: User, purpose: str = TokenPurpose.RESET) -> str:
    """A new single-use link (Prompt 5: stored hashed; 30 minutes for a reset)."""
    return tokens.issue(user, purpose)


def send_password_reset(user: User) -> None:
    product = get_brand()["name"]
    queue_email(
        to_email=user.email,
        user=user,
        kind="password_reset",
        subject=f"Reset your {product} password",
        body=(
            f"Hi {user.full_name},\n\nUse this link within {settings.PASSWORD_RESET_MINUTES} minutes to "
            f"choose a new password. It works once.\n{reset_link(user)}\n\n"
            "If you did not ask for this, you can ignore this email: your password stays the same."
        ),
    )


def send_registration_email(user: User) -> None:
    product = get_brand()["name"]
    queue_email(
        to_email=user.email,
        user=user,
        kind="registration",
        subject=f"Welcome to {product}",
        body=(
            f"Hi {user.full_name},\n\nYour account is ready. We read your resume and filled in "
            "your profile: please check your phone, links, skills, education and experience "
            f"before you apply.\n\n{settings.SITE_URL}/profile"
        ),
    )


def _minutes_text(minutes: int) -> str:
    return (
        "1 hour"
        if minutes == 60
        else (f"{minutes // 60} hours" if minutes % 60 == 0 else f"{minutes} minutes")
    )


def send_password_changed(user: User, *, how: str) -> None:
    """The "Your password was changed" email (and bell), after a reset or a change from Profile."""
    from notifications.services import notify

    notify(
        user,
        kind="password_changed",
        title="Your password was changed",
        body=(
            f"Your password was just changed {how}. Every other device was signed out. If this was "
            "not you, reset it from the sign-in page now and tell your admin."
        ),
        link="/profile",
    )


def send_staff_invite(user: User, invited_by: User) -> None:
    product = get_brand()["name"]
    queue_email(
        to_email=user.email,
        user=user,
        kind="staff_invite",
        subject=f"You have been invited to {product}",
        body=(
            f"Hi {user.full_name},\n\n{invited_by.full_name} created a {user.get_role_display()} "
            f"account for you. Set your password within {_minutes_text(settings.STAFF_INVITE_MINUTES)}:\n"
            f"{reset_link(user, TokenPurpose.INVITE)}\n"
        ),
    )


def revoke_sessions(user: User) -> int:
    from hr.worktime import end_all_sessions

    end_all_sessions(user)
    count = 0
    for token in OutstandingToken.objects.filter(user=user):
        _, created = BlacklistedToken.objects.get_or_create(token=token)
        count += int(created)
    return count
