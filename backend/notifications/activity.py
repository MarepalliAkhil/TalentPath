"""D-178: email activity from the provider's transactional events webhook (Brevo).

POST /api/email/events (EMAIL_EVENTS_SECRET) sends events such as delivered, opened, click,
soft_bounce, hard_bounce, blocked, spam and unsubscribed. Each is matched to the outbox email by
the provider's message id, stored once (idempotent by event id) and shown as a timeline on the
candidate card, the employee profile and the admin email log.

- Opens are labelled "Opened (approximate)": some mail apps open every email automatically (privacy
  proxies) and others block tracking, so an open says little. Nothing in TalentPath decides anything
  from opens.
- A hard bounce marks the address undeliverable (every later email to it is held) and warns the
  person who sent the message. A spam complaint or an unsubscribe stops non-essential emails.
- Without the webhook, an email simply stays at Sent or Failed.
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import EmailEvent, EmailEventKind, EmailOutbox, EmailSuppression, SuppressionReason

# Brevo event names (and a few other providers' spellings) -> our event
EVENT_MAP = {
    "request": "sent",
    "sent": "sent",
    "delivered": "delivered",
    "opened": "opened",
    "unique_opened": "opened",
    "proxy_open": "opened",
    "unique_proxy_open": "opened",
    "open": "opened",
    "click": "clicked",
    "clicked": "clicked",
    "soft_bounce": "soft_bounce",
    "softbounce": "soft_bounce",
    "hard_bounce": "hard_bounce",
    "hardbounce": "hard_bounce",
    "invalid_email": "hard_bounce",
    "blocked": "blocked",
    "spam": "spam",
    "complaint": "spam",
    "unsubscribed": "unsubscribed",
    "unsubscribe": "unsubscribed",
    "error": "failed",
}
# Where an email stands, by its furthest event ("opened" never moves back to "delivered").
RANK = {
    "": 0,
    "sent": 1,
    "delivered": 2,
    "opened": 3,
    "clicked": 4,
    "soft_bounce": 5,
    "blocked": 6,
    "hard_bounce": 7,
    "failed": 7,
    "spam": 8,
    "unsubscribed": 8,
}
LABELS = {
    "sent": "Sent",
    "delivered": "Delivered",
    "opened": "Opened (approximate)",
    "clicked": "Clicked",
    "soft_bounce": "Bounced (temporary)",
    "hard_bounce": "Bounced",
    "blocked": "Blocked by the provider",
    "spam": "Marked as spam",
    "unsubscribed": "Unsubscribed",
    "failed": "Failed",
    "queued": "Queued",
    "held": "Not sent",
}
OPENED_NOTE = (
    "Opens are approximate: some mail apps open every email automatically and others block "
    "tracking, so an open does not prove the person read it. TalentPath never decides anything from it."
)


def _when(item: dict) -> datetime:
    for key in ("ts_event", "ts_epoch", "ts"):
        value = item.get(key)
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if number > 1e11:  # milliseconds
            number /= 1000
        return datetime.fromtimestamp(number, tz=timezone.get_current_timezone())
    raw = item.get("date") or item.get("occurred_at")
    if isinstance(raw, str):
        from django.utils.dateparse import parse_datetime

        parsed = parse_datetime(raw.replace(" ", "T", 1))
        if parsed is not None:
            return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)
    return timezone.now()


def event_key(item: dict, message_id: str, event: str) -> str:
    """The provider's own event id when it sends one; otherwise a hash of what identifies the event
    (message id, event, time and link), so a repeated delivery of the same webhook is ignored."""
    own = item.get("event_id") or item.get("uuid") or item.get("eventId")
    basis = (
        f"id:{own}"
        if own
        else (
            f"{message_id}|{event}|"
            f"{item.get('ts_event') or item.get('ts_epoch') or item.get('ts') or item.get('date')}"
            f"|{item.get('link') or ''}"
        )
    )
    return hashlib.sha256(basis.encode()).hexdigest()


def apply_event(item: dict) -> str:
    """One provider event. Returns "applied", "duplicate" or "ignored"."""
    message_id = str(item.get("message-id") or item.get("messageId") or item.get("message_id") or "").strip()
    raw_event = str(item.get("event") or "").strip().lower()
    event = EVENT_MAP.get(raw_event)
    if not message_id or not event:
        return "ignored"
    email = EmailOutbox.objects.filter(provider_message_id=message_id).first()
    if email is None:
        return "ignored"
    key = event_key(item, message_id, raw_event)
    when = _when(item)
    try:
        with transaction.atomic():
            EmailEvent.objects.create(email=email, event_key=key, event=event, occurred_at=when)
    except IntegrityError:
        return "duplicate"
    if RANK.get(event, 0) >= RANK.get(email.provider_event, 0):
        EmailOutbox.objects.filter(pk=email.pk).update(provider_event=event, provider_event_at=when)
        email.provider_event, email.provider_event_at = event, when
    _consequences(email, event)
    return "applied"


def _consequences(email: EmailOutbox, event: str) -> None:
    reason = {
        "hard_bounce": SuppressionReason.HARD_BOUNCE,
        "spam": SuppressionReason.SPAM,
        "unsubscribed": SuppressionReason.UNSUBSCRIBED,
    }.get(event)
    if reason is None:
        return
    address = email.to_email.strip().lower()
    row, created = EmailSuppression.objects.get_or_create(address=address, defaults={"reason": reason})
    if not created and reason == SuppressionReason.HARD_BOUNCE and row.reason != reason:
        EmailSuppression.objects.filter(pk=row.pk).update(reason=reason)  # undeliverable wins
    from core.audit import audit

    audit(None, "email.suppressed", target=email, reason=reason)
    if reason == SuppressionReason.HARD_BOUNCE and created:
        _warn_sender(email)


def _warn_sender(email: EmailOutbox) -> None:
    """Tell whoever wrote the message that it could not be delivered (thread messages)."""
    from messaging.models import Message
    from messaging.services import person_label, thread_link

    from .services import bell

    message = (
        Message.objects.select_related("thread", "author", "thread__application").filter(email=email).first()
    )
    if message is None or not message.author.is_active:
        return
    thread = message.thread
    bell(
        message.author,
        kind="email_bounced",
        title=f"Email to {person_label(thread, message.author)} bounced",
        body="Their address cannot receive email. Your message is in TalentPath; ask for a new address.",
        link=thread_link(thread, message.author),
        held_until=None,
    )


def suppressed(address: str) -> dict | None:
    row = EmailSuppression.objects.filter(address__iexact=(address or "").strip()).first()
    if row is None:
        return None
    return {"reason": row.reason, "label": row.get_reason_display(), "since": row.created_at.isoformat()}


def timeline(email: EmailOutbox) -> list[dict]:
    """[{event, label, at}] oldest first: Sent (or Queued / Failed), then the provider's events, one
    row per kind of event (its first time; clicks keep the first click)."""
    rows: list[dict] = []
    if email.sent_at:
        rows.append({"event": "sent", "label": LABELS["sent"], "at": email.sent_at.isoformat()})
    elif email.status in ("failed", "held", "queued"):
        rows.append(
            {"event": email.status, "label": LABELS[email.status], "at": email.created_at.isoformat()}
        )
    seen = {"sent"} if email.sent_at else set()
    events = (
        email.events.all()
        if hasattr(email, "_prefetched_objects_cache")
        else email.events.order_by("occurred_at")
    )
    for ev in events:
        if ev.event in seen:
            continue
        seen.add(ev.event)
        row = {"event": ev.event, "label": LABELS.get(ev.event, ev.event), "at": ev.occurred_at.isoformat()}
        if ev.event == "opened":
            row["note"] = OPENED_NOTE
        rows.append(row)
    return rows


def status_label(email: EmailOutbox) -> str:
    if email.provider_event:
        return LABELS.get(email.provider_event, email.provider_event)
    return LABELS.get(email.status, email.get_status_display())


__all__ = ["EmailEventKind", "apply_event", "timeline", "suppressed", "OPENED_NOTE"]
