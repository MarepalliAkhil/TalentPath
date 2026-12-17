"""D-175: message threads API (website and, with a device token, the browser extension).

GET  /api/messages/threads[?application=<id>|?employee=<id>]  threads I may see
POST /api/messages/threads {to, body}                         start (or continue) a conversation
GET  /api/messages/threads/<id>                               one thread; marks it read
POST /api/messages/threads/<id> {body}                         reply
GET  /api/messages/recipients?q=                               people I may contact
GET  /api/messages/templates?to=|thread=                       templates for that conversation
POST /api/messages/draft {to|thread, template}                 a draft to edit (never sent)
GET  /api/messages/attachments/<file id>                       an emailed attachment (thread members)
POST /api/email/inbound                                        inbound parsing (INBOUND_WEBHOOK_SECRET)
POST /api/email/events                                         delivery events (EMAIL_EVENTS_SECRET)
"""

import hashlib
import hmac
import json
import uuid

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import Role
from core.views import PolicyAPIView
from extension.auth import ExtensionAccess, via

from . import drafts, replies, rules, services
from .models import Channel, ThreadKind


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFound() from None


def _thread(request, pk):
    thread = rules.visible_threads(request.user).filter(pk=_uuid(pk)).first()
    if thread is None:
        raise NotFound()
    return thread


def _channel(request) -> str:
    return Channel.EXTENSION if via(request) == "extension" else Channel.WEB


class ThreadsView(ExtensionAccess, PolicyAPIView):
    policy_actions = {"GET": "messages.list", "POST": "messages.send"}
    device_scope = "messages"

    def get(self, request):
        qs = rules.visible_threads(request.user)
        if request.user.role == Role.ADMIN and request.query_params.get("audit") != "1":
            qs = qs.filter(participants__user=request.user)  # ?audit=1: every thread, read only
        if request.query_params.get("application"):
            qs = qs.filter(application_id=_uuid(request.query_params["application"]))
        if request.query_params.get("employee"):
            from hr.models import Employee

            emp = Employee.objects.filter(pk=_uuid(request.query_params["employee"])).first()
            qs = qs.filter(person=emp.user) if emp else qs.none()
        rows = list(qs.order_by("-last_message_at", "-created_at")[:50])
        return Response(
            {
                "results": [services.thread_dict(t, request.user) for t in rows],
                "unread": services.unread_thread_count(request.user),
                "can_start": request.user.role in rules.STARTERS,
                "audit": request.user.role == Role.ADMIN,
            }
        )

    def post(self, request):
        if request.user.role not in rules.STARTERS:
            raise PermissionDenied("Candidates reply in their own conversations.")
        thread = services.get_or_start(request.user, str(request.data.get("to") or ""))
        subject = " ".join(str(request.data.get("subject") or "").split())[:160]
        if subject and not thread.messages.exists():
            # D-183: a new conversation takes the chosen template's subject (the email's subject too).
            from .models import Thread

            Thread.objects.filter(pk=thread.pk).update(subject=subject)
            thread.subject = subject
        services.send(
            thread,
            request.user,
            str(request.data.get("body") or ""),
            channel=_channel(request),
            request=request,
        )
        services.mark_read(thread, request.user)
        return Response(services.thread_dict(thread, request.user, detail=True), status=201)


class ThreadView(ExtensionAccess, PolicyAPIView):
    policy_actions = {"GET": "messages.read", "POST": "messages.send"}
    device_scope = "messages"

    def get(self, request, pk):
        thread = _thread(request, pk)
        services.mark_read(thread, request.user)
        return Response(services.thread_dict(thread, request.user, detail=True))

    def post(self, request, pk):
        thread = _thread(request, pk)
        services.send(
            thread,
            request.user,
            str(request.data.get("body") or ""),
            channel=_channel(request),
            request=request,
        )
        services.mark_read(thread, request.user)
        return Response(services.thread_dict(thread, request.user, detail=True), status=201)


class RecipientsView(ExtensionAccess, PolicyAPIView):
    policy_action = "messages.recipients"
    device_scope = "messages"

    def get(self, request):
        return Response({"results": rules.recipients(request.user, request.query_params.get("q", ""))})


def _context(request, data):
    """(kind, person, job, company, application) for "to" (a new conversation) or "thread"."""
    if data.get("thread"):
        thread = _thread(request, data.get("thread"))
        return thread.kind, thread.person, thread.job, services.company_name(thread), thread.application
    try:
        target = rules.resolve(request.user, str(data.get("to") or ""))
    except PermissionError as exc:
        raise PermissionDenied(str(exc)) from None
    from notifications.candidate_emails import company_for

    company = company_for(target["job"]).name if target["job"] else company_for().name
    return target["kind"], target["person"], target["job"], company, target["application"]


class TemplatesView(ExtensionAccess, PolicyAPIView):
    policy_action = "messages.draft"
    device_scope = "messages"

    def get(self, request):
        kind = request.query_params.get("kind") or ""
        if kind not in ThreadKind.values:
            kind, *_ = _context(request, request.query_params)
        return Response(
            {
                "results": [
                    {"key": t["key"], "label": t["label"], "purpose": t["purpose"]}
                    for t in drafts.template_list(kind)
                ]
            }
        )


class DraftView(ExtensionAccess, PolicyAPIView):
    """A draft to edit, from a template; reworded by HIRA when AI mode is on. Never sent."""

    policy_action = "messages.draft"
    device_scope = "messages"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hira"

    def post(self, request):
        kind, person, job, company, application = _context(request, request.data)
        known, blind = (), False
        if application is not None:
            from ai.copilot import _known
            from applications.blind import is_blind

            known, blind = _known(application), is_blind(application)
        thread = _thread(request, request.data["thread"]) if request.data.get("thread") else None
        result = drafts.draft(
            request.user,
            kind=kind,
            person=person,
            job=job,
            company=company,
            template=str(request.data.get("template") or ""),
            known=known,
            blind=blind,
            thread=thread,
            application=application,
        )
        result["sent"] = False
        return Response(result)


class RewriteView(ExtensionAccess, PolicyAPIView):
    """POST /api/messages/rewrite {text, style: shorter | formal | friendly, thread | to}: a quick
    rewrite of the writer's own draft (D-183). Never sent by itself."""

    policy_action = "messages.draft"
    device_scope = "messages"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hira"

    def post(self, request):
        kind = request.data.get("kind") or request.query_params.get("kind") or ""
        application = None
        if kind not in ThreadKind.values or request.data.get("thread") or request.data.get("to"):
            kind, _person, _job, _company, application = _context(request, request.data)
        known = ()
        if application is not None:
            from ai.copilot import _known

            known = _known(application)
        result = drafts.rewrite(
            request.user,
            text=str(request.data.get("text") or ""),
            style=str(request.data.get("style") or ""),
            kind=kind,
            known=known,
        )
        result["sent"] = False
        return Response(result)


class TranslateView(ExtensionAccess, PolicyAPIView):
    """D-185: GET whether translation is offered (the AI provider must be on); POST
    {text, target: en | hi | te, thread | to} translates a draft, or {message, target} an incoming
    message for reading. Names are replaced by "[first name]" before the model sees the text and put
    back after; numbers, dates, links and placeholders must come back unchanged. Logged in the AI usage
    log; the AI caps apply."""

    policy_actions = {"GET": "messages.read", "POST": "messages.read"}
    device_scope = "messages"
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hira"

    def get(self, request):
        from .translate import LANGUAGES, available

        ok, why = available(request.user)
        return Response(
            {
                "available": ok,
                "reason": why,
                "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
            }
        )

    def post(self, request):
        from .drafts import PLACEHOLDER, _scrub
        from .translate import translate

        target = str(request.data.get("target") or "")
        blind = False
        if not (request.data.get("message") or request.data.get("to") or request.data.get("thread")):
            raise ValidationError(
                {"detail": "Choose a message to translate, or a conversation for the draft."}
            )
        if request.data.get("message"):
            from .models import Message

            message = (
                Message.objects.select_related("thread", "thread__person")
                .filter(pk=_uuid(request.data["message"]))
                .first()
            )
            if message is None or not rules.can_see(request.user, message.thread):
                raise NotFound()
            person, text = message.thread.person, services.body_for(message, request.user)
            blind = PLACEHOLDER in text
        else:
            if request.user.role not in rules.STARTERS:
                raise PermissionDenied("Candidates translate the messages they receive.")
            _kind, person, _job, _company, application = _context(request, request.data)
            text = str(request.data.get("text") or "")
            if application is not None:
                from applications.blind import is_blind

                blind = is_blind(application)
        result = translate(request.user, _scrub(text, person), target)
        if not blind:
            parts = (person.full_name or "").split()
            result["text"] = result["text"].replace(PLACEHOLDER, parts[0] if parts else "there")
        return Response(result)


# ---------------------------------------------------------------- attachments
class AttachmentView(ExtensionAccess, PolicyAPIView):
    """GET /api/messages/attachments/<file id>: a file that came with an email reply, for people who
    may read that thread."""

    policy_action = "messages.read"
    device_scope = "messages"

    def get(self, request, pk):
        from django.http import HttpResponse

        from files.models import StoredFile
        from files.storage import read_file

        from .models import Message

        file_id = str(_uuid(pk))
        message = (
            Message.objects.select_related("thread").filter(attachments__contains=[{"file": file_id}]).first()
        )
        if message is None or not rules.can_see(request.user, message.thread):
            raise NotFound()
        stored = get_object_or_404(StoredFile, pk=file_id)
        response = HttpResponse(read_file(stored), content_type=stored.content_type)
        safe = "".join(c for c in stored.original_name if c.isalnum() or c in "._- ")[:100] or "attachment"
        response["Content-Disposition"] = f'attachment; filename="{safe}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


# ---------------------------------------------------------------- provider webhooks
def _secret_ok(request, secret: str) -> bool:
    """The provider proves itself with the shared secret: an X-Webhook-Secret (or X-Inbound-Secret)
    header, a bearer token, HTTP Basic auth (password), ?key= in the webhook URL, or an HMAC-SHA256
    signature of the raw body (X-TalentPath-Signature: sha256=<hex>). Compared in constant time."""
    if not secret:
        return False
    supplied = [
        request.META.get("HTTP_X_WEBHOOK_SECRET", ""),
        request.META.get("HTTP_X_INBOUND_SECRET", ""),
        request.GET.get("key", ""),
    ]
    auth = request.META.get("HTTP_AUTHORIZATION", "")
    if auth.lower().startswith("bearer "):
        supplied.append(auth[7:].strip())
    if auth.lower().startswith("basic "):
        import base64

        try:
            supplied.append(base64.b64decode(auth[6:]).decode().partition(":")[2])
        except (ValueError, UnicodeDecodeError):
            pass
    if any(s and hmac.compare_digest(s.encode(), secret.encode()) for s in supplied):
        return True
    signature = request.META.get("HTTP_X_TALENTPATH_SIGNATURE", "")
    if signature.startswith("sha256="):
        expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature[7:], expected)
    return False


class _WebhookView(PolicyAPIView):
    authentication_classes = []
    enforce_csrf = False
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_webhook"
    secret_setting = ""

    def _check(self, request) -> None:
        secret = getattr(settings, self.secret_setting, "") or ""
        if not secret:
            raise NotFound("This webhook is not set up.")
        if not _secret_ok(request, secret):
            raise PermissionDenied("Webhook secret missing or wrong.")


class InboundEmailView(_WebhookView):
    """POST /api/email/inbound: replies to thread emails (INBOUND_PROVIDER, Brevo inbound parsing)."""

    policy_action = "email.inbound"
    secret_setting = "INBOUND_WEBHOOK_SECRET"

    def post(self, request):
        self._check(request)
        if not replies.inbound_enabled():
            raise NotFound("Inbound email is not set up.")
        from .inbound import parse_body

        try:
            emails = parse_body(request.body)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from None
        results = [services.accept_reply(email) for email in emails]
        return Response({"results": results})


class EmailEventsView(_WebhookView):
    """POST /api/email/events: the provider's transactional events (EMAIL_EVENTS_SECRET)."""

    policy_action = "email.events"
    secret_setting = "EMAIL_EVENTS_SECRET"

    def post(self, request):
        from notifications.activity import apply_event

        self._check(request)
        try:
            data = json.loads(request.body or b"{}")
        except ValueError:
            raise ValidationError({"detail": "Send JSON."}) from None
        items = data.get("items") if isinstance(data, dict) and "items" in data else data
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            raise ValidationError({"detail": "Unexpected payload."})
        results = [apply_event(item) for item in items[:100] if isinstance(item, dict)]
        return Response(
            {
                "applied": results.count("applied"),
                "duplicates": results.count("duplicate"),
                "ignored": results.count("ignored"),
            }
        )


class OutboxRetryView(PolicyAPIView):
    """POST /api/outbox/<id>/retry {confirm: true}: send a failed email again (admin)."""

    policy_action = "outbox.retry"

    def post(self, request, pk):
        from core.audit import audit
        from core.confirm import require_confirm
        from notifications.delivery import retry_failed
        from notifications.models import EmailOutbox

        email = get_object_or_404(EmailOutbox, pk=_uuid(pk))
        require_confirm(request)
        try:
            status = retry_failed(email)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from None
        audit(request, "outbox.retry", target=email, status=status or "queued")
        email.refresh_from_db()
        return Response({"id": str(email.id), "status": email.status})
