from datetime import timedelta

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.utils import paginate
from core.views import PolicyAPIView

from .models import EmailOutbox, Notification
from .services import issue_ws_ticket, visible_notifications


def notification_dict(n: Notification) -> dict:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "read": n.read_at is not None,
        "created_at": n.created_at.isoformat(),
        "held": bool(n.held_until),  # D-178: arrived during quiet hours
    }


def email_dict(e: EmailOutbox) -> dict:
    return {
        "id": str(e.id),
        "to_email": e.to_email,
        "kind": e.kind,
        "subject": e.subject,
        "body": e.body,
        "attachment": (
            {"name": e.attachment_name, "content_type": e.attachment_type, "content": e.attachment}
            if e.attachment_name
            else None
        ),
        "created_at": e.created_at.isoformat(),
    }


def email_log_dict(e: EmailOutbox) -> dict:
    """Admin email log: delivery status, never credentials (errors are scrubbed when stored)."""
    return {
        **email_dict(e),
        "status": e.status,
        "status_label": e.get_status_display(),
        "provider": e.provider,
        "attempts": e.attempts,
        "last_error": e.last_error,
        "hold_reason": e.hold_reason,
        "sent_at": e.sent_at.isoformat() if e.sent_at else None,
        **activity_dict(e),
    }


def activity_dict(e: EmailOutbox) -> dict:
    """D-178: the email's timeline (Sent, Delivered, Opened (approximate), Clicked, Bounced) from the
    provider's events. Without the events webhook it stays at Sent or Failed."""
    from .activity import timeline

    return {
        "timeline": timeline(e),
        "waiting_for_quiet_hours": bool(
            e.status == "queued"
            and e.next_attempt_at
            and e.next_attempt_at > timezone.now() + timedelta(minutes=5)
        ),
    }


class NotificationListView(PolicyAPIView):
    policy_action = "notifications.list"

    def get(self, request):
        now = timezone.now()
        qs = visible_notifications(request.user, now)
        if request.query_params.get("unread") == "1":
            qs = qs.filter(read_at__isnull=True)
        response = paginate(self, request, qs, notification_dict)
        response.data["unread_count"] = (
            visible_notifications(request.user, now).filter(read_at__isnull=True).count()
        )
        # D-178: held for quiet hours; the bell offers "Show now"
        response.data["held_count"] = Notification.objects.filter(
            user=request.user, held_until__gt=now
        ).count()
        return response


class NotificationReleaseView(PolicyAPIView):
    """POST /api/notifications/release: show the notifications held for quiet hours now."""

    policy_action = "notifications.list"

    def post(self, request):
        now = timezone.now()
        released = Notification.objects.filter(user=request.user, held_until__gt=now).update(held_until=now)
        return Response({"released": released})


class NotificationReadView(PolicyAPIView):
    policy_action = "notifications.read"

    def post(self, request, pk):
        note = get_object_or_404(Notification, pk=pk, user=request.user)
        if note.read_at is None:
            note.read_at = timezone.now()
            note.save(update_fields=["read_at"])
        return Response(notification_dict(note))


class NotificationReadAllView(PolicyAPIView):
    policy_action = "notifications.read_all"

    def post(self, request):
        updated = (
            visible_notifications(request.user).filter(read_at__isnull=True).update(read_at=timezone.now())
        )
        return Response({"updated": updated})


class RealtimeTicketView(PolicyAPIView):
    policy_action = "realtime.ticket"

    def post(self, request):
        return Response(
            {"ticket": issue_ws_ticket(request.user), "expires_in": settings.WS_TICKET_TTL_SECONDS}
        )


class OutboxView(PolicyAPIView):
    policy_action = "outbox.list"

    def get(self, request):
        from .delivery import config_report, provider, status_counts

        qs = EmailOutbox.objects.all()
        to = request.query_params.get("to", "").strip()
        if to:
            qs = qs.filter(to_email__iexact=to)
        state = request.query_params.get("status", "").strip()
        if state:
            qs = qs.filter(status=state)
        response = paginate(self, request, qs, email_log_dict)
        response.data["provider"] = provider()
        response.data["counts"] = status_counts()
        response.data["config"] = config_report()
        return response


class OutboxPreviewView(PolicyAPIView):
    """D-172: every candidate email template rendered with sample, fictional data (admin only)."""

    policy_action = "outbox.list"

    def get(self, request):
        from .candidate_emails import previews

        return Response({"results": previews()})


class DemoInboxView(PolicyAPIView):
    """Lets visitors of the demo read simulated emails sent to *.example addresses."""

    policy_action = "demo.inbox"
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "demo_inbox"

    def get(self, request):
        email = request.query_params.get("email", "").strip().lower()
        if not settings.DEMO_MODE or not email.endswith(".example"):
            raise Http404
        emails = EmailOutbox.objects.filter(to_email__iexact=email)[:10]
        return Response({"results": [email_dict(e) for e in emails]})


# ---------------------------------------------------------------- D-178: email activity
KIND_LABELS = {
    "thread_message": "Message",
    "application_received": "Application received",
    "application_status": "Stage update",
    "interview_slots": "Interview slots",
    "interview_scheduled": "Interview invitation",
    "interview_reminder": "Interview reminder",
    "hr_round_link": "HR round invitation",
    "offer_sent": "Offer",
    "lead_invite": "Invitation to apply",
}


def kind_label(kind: str) -> str:
    return KIND_LABELS.get(kind) or kind.replace("_", " ").capitalize()


def activity_row(e: EmailOutbox) -> dict:
    """One email on a candidate card or an employee profile: its type and timeline only (no subject
    or text, so nothing hidden by blind screening can show here)."""
    from .activity import status_label, timeline

    return {
        "id": str(e.id),
        "kind": e.kind,
        "label": kind_label(e.kind),
        "created_at": e.created_at.isoformat(),
        "status": e.provider_event or e.status,
        "status_label": status_label(e),
        "timeline": timeline(e),
    }


class EmailActivityView(PolicyAPIView):
    """GET /api/email/activity?application=<id> (candidate card) or ?employee=<id> (employee profile).
    The same scope as the page it sits on: the application must be one this person can see; an
    employee's emails are for HR, admin and the employee's own manager."""

    policy_action = "email.activity"

    def get(self, request):
        import uuid

        from rest_framework.exceptions import NotFound

        from .activity import OPENED_NOTE, suppressed

        def _id(value):
            try:
                return uuid.UUID(str(value))
            except ValueError:
                raise NotFound() from None

        user = request.user
        if request.query_params.get("application"):
            from applications.services import visible_applications

            app = visible_applications(user).filter(pk=_id(request.query_params["application"])).first()
            if app is None:
                raise NotFound()
            person = app.candidate
            # Emails about this application carry its reference (every candidate email does).
            qs = EmailOutbox.objects.filter(user=person, body__contains=app.reference)
        elif request.query_params.get("employee"):
            from accounts.models import Role
            from hr.models import Employee

            emp = (
                Employee.objects.select_related("user", "manager")
                .filter(pk=_id(request.query_params["employee"]))
                .first()
            )
            allowed = emp is not None and (
                user.role in (Role.HR, Role.ADMIN)
                or (emp.manager_id is not None and emp.manager.user_id == user.pk)
            )
            if not allowed:
                raise NotFound()
            person = emp.user
            qs = EmailOutbox.objects.filter(user=person)
        else:
            raise NotFound()
        rows = list(qs.prefetch_related("events").order_by("-created_at")[:30])
        return Response(
            {
                "results": [activity_row(e) for e in rows],
                "undeliverable": suppressed(person.email),
                "opened_note": OPENED_NOTE,
            }
        )


class TestNotificationView(PolicyAPIView):
    """POST /api/notifications/test (D-182): a "Test notification" for the person themself, so the
    toast, the bell and the browser extension can be checked end to end (the extension has its own
    door, /api/ext/test-notification). Never held by quiet hours, never emailed; 10 an hour."""

    policy_action = "notifications.test"

    def post(self, request):
        from .services import send_test_notification

        return Response(notification_dict(send_test_notification(request.user, "website")), status=201)
