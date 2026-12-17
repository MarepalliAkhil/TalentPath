import logging
import secrets

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .models import EmailOutbox, Notification

log = logging.getLogger(__name__)


def queue_email(
    *,
    to_email: str,
    subject: str,
    body: str,
    kind: str,
    user=None,
    attachment: tuple | None = None,
    bell: bool = True,
    schedule_send: bool = True,
    rendered: tuple[str, str] | None = None,
    reply_to_address: str = "",
    send_after=None,
) -> EmailOutbox:
    """Write an email to the outbox (branded HTML plus plain text) and hand it to the
    delivery service (D-86), which sends it after the transaction commits.

    `attachment` is an optional (filename, content_type, text) tuple, e.g. an .ics invite.
    `bell`: also show it under the person's bell (without any link, which may be single-use).
    `schedule_send`: False leaves the sending to the caller (`send_test_email` sends at once).
    `rendered`: (plain text, html) already built, e.g. an official candidate email (D-172).
    `send_after`: D-178 quiet hours; the email waits in the outbox until then (the tick sends it).
    """
    from .delivery import SAFETY_NET, schedule
    from .templates import render

    name, ctype, content = attachment or ("", "", "")
    plain, html_body = rendered or render(kind=kind, subject=subject, body=body)
    email = EmailOutbox.objects.create(
        user=user,
        to_email=to_email,
        subject=subject[:200],
        body=plain,
        html_body=html_body,
        kind=kind,
        attachment_name=name[:120],
        attachment_type=ctype[:60],
        attachment=content,
        reply_to_address=reply_to_address[:254],
        next_attempt_at=send_after or timezone.now() + SAFETY_NET,
    )
    if bell and user is not None:
        note = Notification.objects.create(
            user=user, kind=kind, title=subject[:160], body=f"We emailed {to_email} about this."
        )
        push_after_commit(user.pk, live_payload(note))  # D-182: toasts for these too
    if schedule_send and send_after is None:
        schedule(email)
    return email


# D-175: process emails a candidate or employee must get whatever their preferences say
# (interview invitations and offers). Every other category can be switched off on the profile.
ESSENTIAL_KINDS = frozenset(
    {
        "interview_slots",
        "interview_scheduled",
        "interview_link",
        "interview_moved",
        "hr_round_link",
        "offer_sent",
        "offer_revoked",
        # D-178: never held by quiet hours either: an interview within 24 hours, an offer deadline
        "interview_reminder",
        "offer_expired",
    }
)


def suppression(address: str):
    """D-178: the provider told us this address bounced, complained or unsubscribed (or None)."""
    from .models import EmailSuppression

    if not address:
        return None
    return EmailSuppression.objects.filter(address__iexact=address.strip()).first()


def wants_email(user, kind: str) -> bool:
    """Notification preferences: account emails always go; other categories can be switched off.
    D-178: after a spam complaint or an unsubscribe only essential and account emails go."""
    from .templates import category_for

    category = category_for(kind)
    if category == "account" or kind in ESSENTIAL_KINDS:
        return True
    if suppression(getattr(user, "email", "")) is not None:
        return False
    from accounts.models import Profile

    prefs = Profile.objects.filter(user_id=user.pk).values_list("notification_prefs", flat=True).first() or {}
    return prefs.get(category, True) is not False


def user_group(user_id) -> str:
    return f"user_{str(user_id).replace('-', '')}"


def push_realtime(user_id, payload: dict) -> None:
    try:
        from channels.layers import get_channel_layer

        layer = get_channel_layer()
        if layer is not None:
            async_to_sync(layer.group_send)(user_group(user_id), {"type": "notify", "payload": payload})
    except Exception:  # realtime is best effort; polling still works
        log.debug("Realtime push failed", exc_info=True)


def notify(
    user,
    *,
    kind: str,
    title: str,
    body: str = "",
    link: str = "",
    email: bool = True,
    email_link: str = "",
    attachment: tuple | None = None,
    email_content=None,
):
    """Bell notification plus (by default) a simulated email.

    `email_link` overrides the link in the email only (for example a single-use
    scheduling link that must not be stored in the in-app notification).
    `email_content`: a `candidate_emails.Email` (D-172); the email then uses its subject, text and
    HTML instead of the title and body, which stay in the bell.
    """
    from .quiet import hold_until

    held = hold_until(user, kind)
    note = bell(user, kind=kind, title=title, body=body, link=link, held_until=held)
    if email and wants_email(user, kind):
        if email_content is not None:
            queue_email(
                to_email=user.email,
                user=user,
                kind=kind,
                subject=email_content.subject,
                body=email_content.text,
                attachment=attachment,
                bell=False,
                rendered=(email_content.text, email_content.html),
                send_after=held,
            )
        else:
            queue_email(
                to_email=user.email,
                user=user,
                kind=kind,
                subject=title,
                body=f"Hi {user.full_name},\n\n{body}\n\n{settings.SITE_URL}{email_link or link}",
                attachment=attachment,
                bell=False,
                send_after=held,
            )
    return note


_UNSET = object()


def bell(user, *, kind: str, title: str, body: str = "", link: str = "", held_until=_UNSET, now=None):
    """A bell notification (D-178): during the person's quiet hours a non-essential one is held until
    they end (no realtime pop-up), then it appears with the Morning summary."""
    if held_until is _UNSET:
        from .quiet import hold_until

        held_until = hold_until(user, kind, now)
    note = Notification.objects.create(
        user=user, kind=kind, title=title[:160], body=body, link=link[:200], held_until=held_until
    )
    # D-182: after the transaction commits (so the bell's refresh sees the row), and also for held
    # items: the bell count updates, but no toast pops up during quiet hours.
    push_after_commit(user.pk, live_payload(note))
    return note


def live_payload(note) -> dict:
    from .quiet import is_essential

    return {
        "id": str(note.id),
        "title": note.title,
        "body": note.body[:200],
        "kind": note.kind,
        "link": note.link,
        "held": note.held_until is not None,
        "essential": is_essential(note.kind),
    }


def push_after_commit(user_id, payload: dict) -> None:
    from django.db import transaction

    transaction.on_commit(lambda: push_realtime(user_id, payload))


def visible_notifications(user, now=None):
    """The bell: everything not held for quiet hours (held items appear once quiet hours end)."""
    from django.db.models import Q

    now = now or timezone.now()
    return Notification.objects.filter(user=user).filter(Q(held_until__isnull=True) | Q(held_until__lte=now))


def issue_ws_ticket(user) -> str:
    ticket = secrets.token_urlsafe(32)
    cache.set(f"ws-ticket:{ticket}", str(user.pk), settings.WS_TICKET_TTL_SECONDS)
    return ticket


def redeem_ws_ticket(ticket: str) -> str | None:
    """Single use: the ticket is deleted the first time it is redeemed."""
    if not ticket:
        return None
    key = f"ws-ticket:{ticket}"
    user_id = cache.get(key)
    if user_id is not None:
        cache.delete(key)
    return user_id


def send_test_notification(user, via: str):
    """D-182: one test notification (bell, toast and extension); at most 10 an hour per person."""
    from django.core.cache import cache
    from rest_framework.exceptions import Throttled

    key = f"notifications:test:{user.pk}"
    count = cache.get(key, 0)
    if count >= 10:
        raise Throttled(detail="That is enough test notifications for this hour.")
    cache.set(key, count + 1, 3600)
    return bell(
        user,
        kind="test_notification",
        title="Test notification",
        body=f"Sent from the {via} at {timezone.localtime():%H:%M}. If you can see this, notifications work.",
        link="/notifications",
        held_until=None,
    )
