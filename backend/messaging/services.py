"""D-175: message threads: start, send, read, and accept email replies."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Role
from core.audit import audit

from . import replies, rules
from .models import Channel, Direction, Message, Participant, Thread, ThreadKind

STAFF_LABEL = "Talent Acquisition Team"


# ---------------------------------------------------------------- threads
def thread_key(kind, person, job=None, other=None) -> str:
    if kind == ThreadKind.CANDIDATE:
        return f"job:{job.pk}:{person.pk}"
    a, b = sorted([str(person.pk), str(other.pk)])
    return f"pair:{a}:{b}"


def get_or_start(user, recipient_key: str) -> Thread:
    """The thread with a recipient this person may contact (made on first use)."""
    try:
        target = rules.resolve(user, recipient_key)
    except PermissionError as exc:
        raise PermissionDenied(str(exc)) from None
    person, job = target["person"], target["job"]
    if target["kind"] == ThreadKind.CANDIDATE:
        key = thread_key(ThreadKind.CANDIDATE, person, job=job)
        subject = f"Your application for {job.title}"
    else:
        key = thread_key(ThreadKind.EMPLOYEE, person, other=user)
        if target["kind"] == ThreadKind.DIRECT:
            key = "direct:" + key.partition(":")[2]
        subject = f"{user.full_name} and {person.full_name}"
    thread, created = Thread.objects.get_or_create(
        key=key,
        defaults={
            "kind": target["kind"],
            "subject": subject[:160],
            "person": person,
            "application": target["application"],
            "job": job,
            "created_by": user,
        },
    )
    if created:
        Participant.objects.get_or_create(thread=thread, user=person)
        audit(None, "messages.thread_started", actor=user, target=thread, kind=thread.kind)
    if thread.kind != ThreadKind.CANDIDATE:
        Participant.objects.get_or_create(thread=thread, user=user)
    return thread


def _member(thread, user) -> Participant:
    member, _ = Participant.objects.get_or_create(thread=thread, user=user)
    return member


def company_name(thread) -> str:
    from notifications.candidate_emails import company_for

    return company_for(thread.job).name if thread.job_id else company_for().name


def author_label(message, viewer) -> str:
    """How an author is shown: staff names to staff; a candidate sees '<name>, Talent Acquisition
    Team' for staff; a blind candidate is shown to staff by their candidate code."""
    author = message.author
    if author.pk == viewer.pk:
        return "You"
    thread = message.thread
    if author.pk == thread.person_id:
        return person_label(thread, viewer)
    if viewer.role == Role.CANDIDATE:
        return f"{author.full_name}, {STAFF_LABEL}"
    return author.full_name


def person_label(thread, viewer) -> str:
    if thread.person_id == viewer.pk:
        return "You"
    if thread.kind == ThreadKind.CANDIDATE and thread.application_id:
        from applications.blind import is_blind

        if is_blind(thread.application):
            return thread.application.candidate_code
    return thread.person.full_name


# ---------------------------------------------------------------- delivery status
STATUS_LABELS = {
    "queued": "Queued",
    "sent": "Sent",
    "delivered": "Delivered",
    "opened": "Opened (approximate)",
    "failed": "Failed",
    "bounced": "Bounced",
    "received": "Received",
    "in_app": "In TalentPath",
}


def delivery_status(message) -> str:
    """queued, sent, delivered, opened (only when the provider reports it), failed; replies that
    came in by email are "received", and messages with no email (staff to staff in the app) are
    "in_app"."""
    if message.channel == Channel.EMAIL:
        return "received"
    email = message.email
    if email is None:
        return "in_app"
    event = email.provider_event
    if event in ("hard_bounce", "soft_bounce", "blocked", "failed", "bounced"):
        return "bounced" if event != "failed" else "failed"
    if event in ("delivered", "opened", "clicked", "spam", "unsubscribed"):
        return "opened" if event in ("opened", "clicked") else "delivered"
    return {"queued": "queued", "held": "queued", "sent": "sent", "failed": "failed"}.get(
        email.status, "queued"
    )


# ---------------------------------------------------------------- sending
def _check_text(thread, author, body: str) -> str:
    body = (body or "").strip()
    if not body:
        raise ValidationError({"body": "Write a message first."})
    if len(body) > replies.MAX_BODY:
        raise ValidationError({"body": f"Keep a message under {replies.MAX_BODY} characters."})
    if thread.kind == ThreadKind.CANDIDATE and author.pk != thread.person_id and thread.application_id:
        from ai.copilot import _known, message_problem

        from .drafts import PLACEHOLDER

        problem = message_problem(body.replace(PLACEHOLDER, ""), _known(thread.application))
        if problem:
            raise ValidationError({"body": problem})
    return body


def body_for(message, viewer) -> str:
    """The text as this viewer may see it. A blind draft is stored with "[first name]": the candidate
    (and the email) get their first name; staff see it only once the application is not blind."""
    from .drafts import PLACEHOLDER

    body = message.body
    if PLACEHOLDER not in body:
        return body
    thread = message.thread
    hidden = False
    if viewer is not None and viewer.pk != thread.person_id and thread.application_id:
        from applications.blind import is_blind

        hidden = is_blind(thread.application)
    if hidden:
        return body
    parts = (thread.person.full_name or "").split()
    return body.replace(PLACEHOLDER, parts[0] if parts else "there")


def send(thread: Thread, author, body: str, *, channel: str = Channel.WEB, request=None) -> Message:
    """Post a message; the people it is for get a bell notification and an email (preferences
    allowing: messages are not essential emails). The email carries the thread's signed Reply-To when
    inbound parsing is set up, and always a "Reply in TalentPath" button."""
    if not rules.can_post(author, thread):
        raise PermissionDenied("You cannot write in this conversation.")
    body = _check_text(thread, author, body)
    with transaction.atomic():
        direction = Direction.INCOMING if author.pk == thread.person_id else Direction.OUTGOING
        message = Message.objects.create(
            thread=thread, author=author, body=body, channel=channel, direction=direction
        )
        now = message.created_at
        Thread.objects.filter(pk=thread.pk).update(last_message_at=now, last_author=author)
        thread.last_message_at, thread.last_author = now, author
        mine = _member(thread, author)
        Participant.objects.filter(pk=mine.pk).update(last_read_at=now)
        recipients = _recipients(thread, author)
        for member in recipients:
            email = _deliver(thread, message, member)
            if member.user_id == thread.person_id and email is not None:
                Message.objects.filter(pk=message.pk).update(email=email)
                message.email = email
    audit(
        request,
        "messages.sent",
        actor=author,
        target=thread,
        channel=channel,
        recipients=len(recipients),
    )
    return message


def _recipients(thread, author) -> list[Participant]:
    """Who hears about a message: the thread's person when staff write; the staff members of the
    thread when the person writes (or, before any staff member is in it, its creator)."""
    if author.pk != thread.person_id:
        return [_member(thread, thread.person)]
    staff = list(Participant.objects.filter(thread=thread).exclude(user=author).select_related("user"))
    if not staff and thread.created_by_id:
        staff = [_member(thread, thread.created_by)]
    return [m for m in staff if m.user.is_active]


def _deliver(thread, message, member):
    """A bell notification (held during quiet hours unless essential; the extension sees it too) and
    an email, preferences allowing. Returns the email, or None."""
    from django.conf import settings

    from notifications.quiet import hold_until
    from notifications.services import bell, queue_email, wants_email

    user = member.user
    link = thread_link(thread, user)
    who = author_label(message, user)
    incoming = message.channel == Channel.EMAIL
    title = (f"Reply from {who}" if incoming else f"New message from {who}")[:160]
    preview = body_for(message, user)[:140]
    held = hold_until(user, "thread_message")
    bell(user, kind="thread_message", title=title, body=preview, link=link, held_until=held)
    if not wants_email(user, "thread_message"):
        return None
    built = message_email(thread, message, user, link)
    return queue_email(
        to_email=user.email,
        user=user,
        kind="thread_message",
        subject=built.subject,
        body=built.text,
        rendered=(built.text, built.html),
        bell=False,
        # Fallback mode (no inbound parsing): the no-reply sender; people answer in TalentPath.
        reply_to_address=replies.reply_address(member) or settings.EMAIL_FROM_ADDRESS,
        send_after=held,
    )


def thread_link(thread, user) -> str:
    return f"/messages/{thread.pk}"


def message_email(thread, message, user, link):
    """The email for one new message: the company layout for candidates, the standard layout for
    employees. Never includes notes, scores or anyone else's data, only this message."""
    from django.conf import settings

    from notifications.candidate_emails import Content, company_for, first_name, render, site_link

    company = company_for(thread.job) if thread.job_id else company_for()
    who = author_label(message, user)
    text = body_for(message, user)
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    rows = [("From", who)]
    if thread.job_id:
        rows.append(("Position", thread.job.title))
    if thread.application_id:
        rows.append(("Reference", thread.application.reference))
    notes = ["Reply to this email, or use the button to answer in TalentPath."]
    if not replies.inbound_enabled():
        notes = ["Please do not reply to this email: answer with the button above, in TalentPath."]
    content = Content(
        template="message",
        subject=f"{who}: {thread.subject}"[:200]
        if user.role != Role.CANDIDATE
        else f"New message about {thread.subject.lower()}"[:200],
        preheader=text[:90],
        first_name=first_name(user),
        intro=paragraphs or [text],
        summary=rows,
        steps=[],
        button="Reply in TalentPath",
        link=site_link(link),
        notes=notes,
        closing="Thank you.",
        essential=False,
        preferences_link=f"{settings.SITE_URL.rstrip('/')}/profile#email-preferences",
    )
    return render(content, company)


# ---------------------------------------------------------------- reading
def mark_read(thread, user) -> None:
    Participant.objects.filter(thread=thread, user=user).update(last_read_at=timezone.now())


def unread_thread_count(user) -> int:
    ids = set(Participant.objects.filter(user=user).values_list("thread_id", flat=True))
    if not ids:
        return 0
    count = 0
    for member in Participant.objects.filter(user=user, thread_id__in=ids).select_related("thread"):
        t = member.thread
        if (
            t.last_message_at
            and t.last_author_id != user.pk
            and (member.last_read_at is None or member.last_read_at < t.last_message_at)
        ):
            count += 1
    return count


def is_unread(thread, user) -> bool:
    member = Participant.objects.filter(thread=thread, user=user).first()
    if member is None or not thread.last_message_at or thread.last_author_id == user.pk:
        return False
    return member.last_read_at is None or member.last_read_at < thread.last_message_at


def thread_dict(thread, viewer, *, detail=False) -> dict:
    last = thread.messages.order_by("-created_at").select_related("author").first()
    data = {
        "id": str(thread.id),
        "kind": thread.kind,
        "subject": thread.subject,
        "with": person_label(thread, viewer)
        if viewer.pk != thread.person_id
        else f"{STAFF_LABEL}, {company_name(thread)}",
        "job": {"id": str(thread.job_id), "title": thread.job.title} if thread.job_id else None,
        "application_id": str(thread.application_id) if thread.application_id else None,
        "reference": thread.application.reference if thread.application_id else None,
        "last_message_at": thread.last_message_at.isoformat() if thread.last_message_at else None,
        "preview": (body_for(last, viewer)[:120] if last else ""),
        "last_from": author_label(last, viewer) if last else "",
        "unread": is_unread(thread, viewer),
        "link": thread_link(thread, viewer),
    }
    if detail:
        data["messages"] = [
            message_dict(m, viewer)
            for m in thread.messages.select_related(
                "author", "email", "thread__application", "thread__person"
            )
        ]
        data["reply_by_email"] = replies.inbound_enabled()
        data["audit_view"] = rules.is_audit_view(viewer, thread)
        data["can_reply"] = rules.can_post(viewer, thread)
        data["email_warning"] = _email_warning(thread, viewer)
    return data


def _email_warning(thread, viewer) -> str:
    """D-178: warn the writer when the person's address bounced or opted out of messages."""
    if viewer.pk == thread.person_id:
        return ""
    from notifications.activity import suppressed

    row = suppressed(thread.person.email)
    if row is None:
        return ""
    if row["reason"] == "hard_bounce":
        return (
            "Their email address bounced: they will not get emails. "
            "They can still read messages in TalentPath."
        )
    return "They asked for no more non-essential emails: they will see your message in TalentPath only."


def message_dict(message, viewer) -> dict:
    status = delivery_status(message)
    return {
        "id": str(message.id),
        "author": author_label(message, viewer),
        "mine": message.author_id == viewer.pk,
        "body": body_for(message, viewer),
        "channel": message.channel,
        "direction": message.direction,
        "status": status,
        "status_label": STATUS_LABELS[status],
        "attachments": [_attachment_dict(a) for a in message.attachments or []],
        "original": message.raw_text if message.raw_text and viewer.role != Role.CANDIDATE else "",
        "created_at": message.created_at.isoformat(),
    }


def _attachment_dict(item: dict) -> dict:
    out = {k: item.get(k) for k in ("name", "type", "size", "accepted", "reason")}
    if item.get("file"):
        out["url"] = f"/api/messages/attachments/{item['file']}"
    return out


# ---------------------------------------------------------------- email replies
def accept_reply(email) -> dict:
    """One parsed inbound email (messaging.inbound.InboundEmail). Returns {"status": ...}. Unknown
    or tampered addresses and wrong senders are dropped; the log says only which rule dropped it."""
    import logging

    log = logging.getLogger(__name__)
    key = next((k for k in (replies.key_from_address(a) for a in email.recipients) if k), None)
    if key is None:
        log.info("inbound reply dropped: no valid thread address")
        return {"status": "ignored"}
    member = Participant.objects.select_related("thread", "user").filter(reply_key=key).first()
    if member is None:
        log.info("inbound reply dropped: unknown thread address")
        return {"status": "ignored"}
    if not email.sender or email.sender != member.user.email.lower():
        log.info("inbound reply dropped: sender is not the thread member")
        audit(None, "messages.reply_rejected", target=member.thread, reason="sender does not match")
        return {"status": "rejected"}
    body = replies.strip_reply(email.text)
    thread, user = member.thread, member.user
    if not rules.can_post(user, thread):
        return {"status": "rejected"}
    attachments = _store_attachments(email.attachments, user)
    if not body and not any(a["accepted"] for a in attachments):
        return {"status": "ignored"}
    with transaction.atomic():
        message = Message.objects.create(
            thread=thread,
            author=user,
            body=body or "(Attachment only)",
            channel=Channel.EMAIL,
            direction=Direction.INCOMING if user.pk == thread.person_id else Direction.OUTGOING,
            raw_text=(email.raw_text or email.text or "")[: replies.MAX_RAW],
            attachments=attachments,
        )
        Thread.objects.filter(pk=thread.pk).update(last_message_at=message.created_at, last_author=user)
        thread.last_message_at, thread.last_author = message.created_at, user
        Participant.objects.filter(pk=member.pk).update(last_read_at=message.created_at)
        for other in _recipients(thread, user):
            _deliver(thread, message, other)
    audit(None, "messages.reply_received", actor=user, target=thread, attachments=len(attachments))
    return {"status": "added", "message": str(message.id)}


def _store_attachments(items, owner) -> list[dict]:
    """Accepted types and sizes are fetched and stored like other uploads (encrypted, in the
    database); the rest are listed with the reason they were not accepted."""
    import logging

    from files.storage import save_file

    out = []
    for i, item in enumerate(items or []):
        reason = replies.check_attachment(i, item.name, item.content_type, item.size)
        row = {
            "name": item.name,
            "type": item.content_type,
            "size": item.size,
            "accepted": not reason,
            "reason": reason,
        }
        if not reason:
            try:
                raw = item.fetch()
            except Exception:  # the provider could not give us the file: keep the reply anyway
                logging.getLogger(__name__).warning("inbound attachment could not be fetched")
                raw = b""
            if not raw or len(raw) > replies.MAX_ATTACHMENT_BYTES:
                row.update(
                    accepted=False, reason="The file could not be received. Ask them to upload it instead."
                )
            else:
                stored = save_file(
                    owner=owner, original_name=item.name, content_type=item.content_type, raw=raw
                )
                row.update(file=str(stored.pk), size=len(raw))
        out.append(row)
    return out
