"""Questions for HR (Prompt 10). HIRA prepares one only after the person confirms a card; HR answers it."""

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Role, User
from core.audit import audit
from notifications.services import notify

from .models import HRTicket, TicketStatus


def ticket_dict(t: HRTicket, *, for_hr=False) -> dict:
    out = {
        "id": str(t.id),
        "subject": t.subject,
        "question": t.question,
        "status": t.status,
        "status_label": t.get_status_display(),
        "answer": t.answer,
        "answered_by": t.answered_by.full_name if t.answered_by_id else None,
        "answered_at": t.answered_at.isoformat() if t.answered_at else None,
        "created_at": t.created_at.isoformat(),
    }
    if for_hr:
        out["asked_by"] = {"name": t.user.full_name, "role": t.user.role}
    return out


def raise_ticket(user, question: str, request=None) -> HRTicket:
    question = " ".join((question or "").split())
    if len(question) < 10:
        raise ValidationError({"question": "Write the question in a sentence (at least 10 characters)."})
    subject = question[:157] + "..." if len(question) > 160 else question
    ticket = HRTicket.objects.create(user=user, subject=subject, question=question[:2000])
    audit(request, "hr.ticket_raised", actor=user, target=ticket)
    for person in User.objects.filter(role=Role.HR, is_active=True):
        notify(
            person,
            kind="hr_ticket",
            title=f"A question for HR from {user.full_name}",
            body=subject,
            link="/hr/tickets",
        )
    return ticket


def answer_ticket(ticket: HRTicket, actor, answer: str, request=None) -> HRTicket:
    answer = (answer or "").strip()
    if ticket.status != TicketStatus.OPEN:
        raise ValidationError({"status": "This question was already answered."})
    if len(answer) < 5:
        raise ValidationError({"answer": "Write an answer (at least 5 characters)."})
    ticket.answer, ticket.status = answer[:4000], TicketStatus.ANSWERED
    ticket.answered_by, ticket.answered_at = actor, timezone.now()
    ticket.save()
    audit(request, "hr.ticket_answered", actor=actor, target=ticket)
    notify(
        ticket.user,
        kind="hr_ticket_answered",
        title="HR answered your question",
        body=ticket.subject,
        link="/hr/tickets",
    )
    return ticket
