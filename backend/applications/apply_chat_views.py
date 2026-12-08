"""Apply with HIRA (D-144..D-149): the endpoints.

Unauthenticated start (D-147):
    POST /api/apply-chat/start    {email, website, started_at}  -> a one-time code by email (bot check,
                                   rate limits; the same answer whether or not the email has an account;
                                   an existing account gets a "please sign in" email instead of a code)
    POST /api/apply-chat/verify   {email, code}                 -> a short-lived ticket
    POST /api/apply-chat/account  {ticket, full_name, password, accept_terms} -> candidate account, signed in
The password goes only to /account (a secure field on the page), never into the conversation.

Signed-in candidate:
    GET    /api/apply-chat/jobs/<slug>             the chat (opens it with HIRA's welcome)
    POST   /api/apply-chat/jobs/<slug>/message     {text | chip | action, key}
    POST   /api/apply-chat/jobs/<slug>/resume      multipart "resume"
    POST   /api/apply-chat/jobs/<slug>/submit      {info_true, accept_terms}: the candidate's button
    POST   /api/apply-chat/jobs/<slug>/later       email a resume-later link
    GET    /api/apply-chat/jobs/<slug>/transcript  the candidate's own transcript
    DELETE /api/apply-chat/jobs/<slug>/transcript  delete it
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import Role, User
from core.audit import audit
from core.contact import looks_automated
from core.views import PolicyAPIView
from jobs.models import Job

from . import hira_apply
from .models import Application, ApplyChat, EmailCode

CODE_MINUTES = 10
CODE_ATTEMPTS = 5
CODES_PER_HOUR = 3
TICKET_SECONDS = 15 * 60
LATER_DAYS = 14
GENERIC = "If that email can be used, a 6-digit code is on its way. It expires in 10 minutes."


class PostThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        if request.method != "POST":
            return True
        return super().allow_request(request, view)


def _key(value: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def email_hash(email: str) -> str:
    return _key("apply-email:" + email.strip().lower())


def code_hash(email: str, code: str) -> str:
    return _key(f"apply-code:{email_hash(email)}:{code}")


class _Email(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class StartView(PolicyAPIView):
    policy_action = "apply_chat.start"
    throttle_classes = [PostThrottle]
    throttle_scope = "apply_code"

    def post(self, request):
        from notifications.services import queue_email

        if looks_automated(request.data):
            audit(request, "apply_chat.blocked")
            return Response({"detail": GENERIC}, status=202)
        data = _Email(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].strip().lower()
        digest = email_hash(email)
        now = timezone.now()
        recent = EmailCode.objects.filter(email_hash=digest, created_at__gte=now - timedelta(hours=1)).count()
        if recent >= CODES_PER_HOUR:
            audit(request, "apply_chat.code_limited")
            return Response({"detail": GENERIC}, status=202)
        site = settings.SITE_URL
        if User.objects.filter(email__iexact=email).exists():
            queue_email(
                to_email=email,
                kind="apply_sign_in",
                subject="You already have an account",
                body=(
                    "Someone (we hope you) started applying with HIRA using this email. You already have an "
                    "account, so please sign in to continue: your answers and resume stay in one place.\n\n"
                    f"{site}/login"
                ),
            )
            audit(request, "apply_chat.existing_account")
            return Response({"detail": GENERIC}, status=202)
        code = f"{secrets.randbelow(1_000_000):06d}"
        with transaction.atomic():
            EmailCode.objects.filter(email_hash=digest, used_at__isnull=True).update(
                expires_at=now
            )  # only the newest code works
            EmailCode.objects.create(
                email_hash=digest,
                code_hash=code_hash(email, code),
                expires_at=now + timedelta(minutes=CODE_MINUTES),
            )
            queue_email(
                to_email=email,
                kind="apply_code",
                subject="Your TalentPath code",
                body=(
                    f"Your one-time code is {code}. It expires in {CODE_MINUTES} minutes and works once.\n\n"
                    "If you did not ask for it, you can ignore this email.\n\n"
                    f"{site}/jobs"
                ),
            )
        audit(request, "apply_chat.code_sent")
        return Response({"detail": GENERIC}, status=202)


class _Verify(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit code."})


BAD_CODE = "That code is not right or has expired. Ask for a new one."


class VerifyView(PolicyAPIView):
    policy_action = "apply_chat.verify"
    throttle_classes = [PostThrottle]
    throttle_scope = "apply_code"

    def post(self, request):
        data = _Verify(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].strip().lower()
        now = timezone.now()
        with transaction.atomic():
            row = (
                EmailCode.objects.select_for_update()
                .filter(email_hash=email_hash(email), used_at__isnull=True, expires_at__gt=now)
                .order_by("-created_at")
                .first()
            )
            if row is None or row.attempts >= CODE_ATTEMPTS:
                return Response({"code": [BAD_CODE]}, status=400)
            if not hmac.compare_digest(row.code_hash, code_hash(email, data.validated_data["code"])):
                row.attempts += 1
                row.save(update_fields=["attempts"])
                return Response({"code": [BAD_CODE]}, status=400)
            row.used_at = now
            row.save(update_fields=["used_at"])
        ticket = signing.dumps({"e": email, "c": str(row.id)}, salt="apply-chat-ticket")
        audit(request, "apply_chat.code_verified")
        return Response({"ticket": ticket, "email": email})


class _Account(serializers.Serializer):
    ticket = serializers.CharField(max_length=600)
    full_name = serializers.CharField(min_length=2, max_length=120, trim_whitespace=True)
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)
    accept_terms = serializers.BooleanField(default=False)

    def validate_accept_terms(self, value):
        if not value:
            raise serializers.ValidationError("Accept the Terms and the Privacy Policy to create an account.")
        return value


class AccountView(PolicyAPIView):
    """The verified email becomes a candidate account; the resume comes next, inside the chat."""

    policy_action = "apply_chat.account"
    throttle_classes = [PostThrottle]
    throttle_scope = "register"

    def post(self, request):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError

        from accounts.services import create_user, send_registration_email
        from accounts.views import _signed_in_response

        data = _Account(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        try:
            ticket = signing.loads(v["ticket"], salt="apply-chat-ticket", max_age=TICKET_SECONDS)
        except signing.BadSignature:
            return Response({"ticket": ["This step has expired. Ask for a new code."]}, status=400)
        email = ticket["e"]
        try:
            validate_password(v["password"], user=User(email=email, full_name=v["full_name"]))
        except DjangoValidationError as exc:
            return Response({"password": list(exc.messages)}, status=400)
        with transaction.atomic():
            row = EmailCode.objects.select_for_update().filter(pk=ticket["c"]).first()
            if row is None or row.used_at is None or row.account_created_at is not None:
                return Response({"ticket": ["This step has expired. Ask for a new code."]}, status=400)
            if User.objects.filter(email__iexact=email).exists():
                return Response(
                    {"email": ["An account with this email already exists. Please sign in."]}, 400
                )
            user = create_user(
                email=email, full_name=v["full_name"], role=Role.CANDIDATE, password=v["password"]
            )
            row.account_created_at = timezone.now()
            row.save(update_fields=["account_created_at"])
        audit(request, "auth.register", actor=user, target=user, via="apply_chat")
        send_registration_email(user)
        return _signed_in_response(user, status.HTTP_201_CREATED)


def _job(slug):
    return get_object_or_404(Job.objects.public().select_related("company"), slug=slug)


def _already(user, job) -> bool:
    return Application.objects.filter(candidate=user, job=job).exists()


class ChatView(PolicyAPIView):
    policy_action = "apply_chat.use"

    def get(self, request, slug):
        job = _job(slug)
        later = request.query_params.get("later")
        if later:
            try:
                token = signing.loads(later, salt="apply-chat-later", max_age=LATER_DAYS * 86400)
            except signing.BadSignature:
                return Response(
                    {"detail": "This link has expired. Your draft may still be here."}, status=400
                )
            if token.get("u") != str(request.user.id) or token.get("j") != job.slug:
                return Response({"detail": "This link is for a different account."}, status=403)
        chat = ApplyChat.objects.filter(candidate=request.user, job=job).first()
        if _already(request.user, job) and chat is None:
            return Response(
                {"detail": "You have already applied for this job.", "already_applied": True}, 409
            )
        chat, _new = hira_apply.open_chat(request.user, job)
        return Response(hira_apply.view(chat, request.user, job, full=True))


class _Message(serializers.Serializer):
    text = serializers.CharField(max_length=hira_apply.MAX_TEXT, required=False, allow_blank=True)
    chip = serializers.CharField(max_length=120, required=False, allow_blank=True)
    action = serializers.ChoiceField(
        choices=["back", "edit", "confirm_all", "drop"], required=False, allow_blank=True
    )
    key = serializers.CharField(max_length=60, required=False, allow_blank=True)

    def validate(self, attrs):
        if not (attrs.get("text", "").strip() or attrs.get("chip") or attrs.get("action")):
            raise serializers.ValidationError("Type a message or choose an option.")
        return attrs


def _chat_for(request, slug):
    job = _job(slug)
    chat = ApplyChat.objects.filter(candidate=request.user, job=job).first()
    if chat is None:
        chat, _ = hira_apply.open_chat(request.user, job)
    return job, chat


class MessageView(PolicyAPIView):
    policy_action = "apply_chat.use"
    throttle_classes = [PostThrottle]
    throttle_scope = "apply_chat"

    def post(self, request, slug):
        data = _Message(data=request.data)
        data.is_valid(raise_exception=True)
        job, chat = _chat_for(request, slug)
        return Response(hira_apply.handle(chat, request.user, job, data.validated_data))


class ResumeView(PolicyAPIView):
    policy_action = "apply_chat.use"
    throttle_classes = [PostThrottle]
    throttle_scope = "upload"

    def post(self, request, slug):
        from core.demo import check_demo_upload

        upload = request.FILES.get("resume")
        if upload is None:
            return Response({"resume": ["Attach your resume (PDF or DOCX)."]}, status=400)
        if upload.size > settings.RESUME_MAX_BYTES:
            return Response({"resume": ["Resumes must be 5 MB or smaller."]}, status=400)
        raw = upload.read(settings.RESUME_MAX_BYTES + 1)
        check_demo_upload(request.user, len(raw))
        job, chat = _chat_for(request, slug)
        return Response(hira_apply.upload_resume(chat, request.user, job, upload.name, raw, request))


class _Submit(serializers.Serializer):
    info_true = serializers.BooleanField(default=False)
    accept_terms = serializers.BooleanField(default=False)


class SubmitView(PolicyAPIView):
    """The candidate's own Submit button on the review card. The chat itself never calls this."""

    policy_action = "apply_chat.submit"
    throttle_classes = [PostThrottle]
    throttle_scope = "upload"

    def post(self, request, slug):
        data = _Submit(data=request.data)
        data.is_valid(raise_exception=True)
        job = _job(slug)
        chat = ApplyChat.objects.filter(candidate=request.user, job=job).first()
        if chat is None:
            return Response({"detail": "Start the application with HIRA first."}, status=400)
        if _already(request.user, job):
            return Response({"detail": "You have already applied for this job."}, status=409)
        return Response(hira_apply.submit(chat, request, job, **data.validated_data), status=201)


class LaterView(PolicyAPIView):
    """Save and continue later: the draft is already saved; this emails a link (valid 14 days) that only
    works for the same signed-in account."""

    policy_action = "apply_chat.use"
    throttle_classes = [PostThrottle]
    throttle_scope = "apply_code"

    def post(self, request, slug):
        from notifications.services import queue_email

        job, chat = _chat_for(request, slug)
        token = signing.dumps({"u": str(request.user.id), "j": job.slug}, salt="apply-chat-later")
        queue_email(
            to_email=request.user.email,
            user=request.user,
            kind="apply_later",
            subject=f"Continue your application: {job.title}",
            body=(
                f"Hi {request.user.full_name},\n\nYour application for {job.title} is saved as a "
                f"draft. It is kept for {hira_apply.DRAFT_DAYS} days; after that it is deleted.\n\n"
                f"{settings.SITE_URL}/jobs/{job.slug}/apply-chat?later={token}"
            ),
            bell=False,
        )
        lang = hira_apply._load(chat)[1].get("lang", "en")
        audit(request, "apply_chat.later", target=chat)
        return Response({"detail": hira_apply.t(lang, "later")}, status=202)


class TranscriptView(PolicyAPIView):
    """Only the candidate's own transcript; recruiters see the structured application, never this."""

    policy_action = "apply_chat.transcript"

    def get(self, request, slug):
        job = _job(slug)
        chat = get_object_or_404(ApplyChat, candidate=request.user, job=job)
        transcript, _ = hira_apply._load(chat)
        return Response(
            {
                "job": {"slug": job.slug, "title": job.title},
                "messages": transcript,
                "kept_until": (chat.updated_at + timedelta(days=hira_apply.RETENTION_DAYS))
                .date()
                .isoformat(),
            }
        )

    def delete(self, request, slug):
        job = _job(slug)
        deleted, _ = ApplyChat.objects.filter(candidate=request.user, job=job).delete()
        audit(request, "apply_chat.transcript_deleted", job=str(job.id), deleted=bool(deleted))
        return Response(status=status.HTTP_204_NO_CONTENT)
