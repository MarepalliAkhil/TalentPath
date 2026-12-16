"""Email delivery (D-86): one service, three providers chosen by EMAIL_PROVIDER.

- "console" (default, and in tests): nothing leaves the machine; one log line per email
  (masked recipient, kind, subject; never the body, which can hold sign-in links).
- "smtp": Django's SMTP backend, for local use with a Gmail App Password
  (EMAIL_HOST_USER / EMAIL_HOST_PASSWORD).
- "api": an HTTPS email API (Brevo or Resend, EMAIL_API_PROVIDER + EMAIL_API_KEY), for
  Render, whose free plan blocks outgoing SMTP ports.

Every email is first written to the outbox (the in-app copy and the send log). Real
providers then send it after the transaction commits, in a background thread so a request
never waits for a mail server. Safety before anything leaves:
- reserved and fake domains (example.com/.net/.org, .example, .test, .invalid, .localhost and
  the seeded demo domain) are never sent: they stay in the outbox as "held";
- EMAIL_ALLOWLIST, when set, limits real sends to the listed addresses (or @domains);
- per recipient per hour, everyone per hour and per day caps: an email over a limit stays
  "queued" and goes when the window frees up (Prompt 5; Gmail allows a limited number a day);
failures retry with backoff (1, 5, 15, 60 minutes) and are picked up again by the tick (production)
or, during local development, by the small worker `runserver` starts (start_dev_worker, EMAIL_DEV_WORKER).
Credentials only ever come from the environment and are scrubbed from any stored error.
"""

import json
import logging
import re
import threading
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import close_old_connections, connection, transaction
from django.utils import timezone

from .models import EmailOutbox, EmailStatus

log = logging.getLogger("talentpath.email")

PROVIDERS = ("console", "smtp", "api")
API_PROVIDERS = ("brevo", "resend")
RESERVED_SUFFIXES = (".example", ".test", ".invalid", ".localhost")
# Exact domains that are reserved or fake (RFC 2606 / 6761) plus the seeded demo domain.
RESERVED_DOMAINS = (
    "example",
    "test",
    "invalid",
    "localhost",
    "example.com",
    "example.net",
    "example.org",
    "demo.example",
)
# Waiting for a rate-limit window: when to look again.
LIMIT_WAIT = {
    "Limit reached for this recipient this hour": timedelta(minutes=15),
    "Hourly email limit reached": timedelta(minutes=10),
    "Daily email cap reached": timedelta(hours=1),
}
BACKOFF_MINUTES = (1, 5, 15, 60)
LEASE = timedelta(minutes=2)
SAFETY_NET = timedelta(minutes=10)  # if a send thread dies, the tick picks the email up after this
API_URLS = {
    "brevo": "https://api.brevo.com/v3/smtp/email",
    "resend": "https://api.resend.com/emails",
}


class EmailConfigError(RuntimeError):
    pass


def provider() -> str:
    name = (getattr(settings, "EMAIL_PROVIDER", "console") or "console").strip().lower()
    if name not in PROVIDERS:
        raise EmailConfigError(f"EMAIL_PROVIDER must be one of {', '.join(PROVIDERS)}.")
    return name


def mask(address: str) -> str:
    local, _, domain = (address or "").partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def _secrets() -> list[str]:
    values = [
        getattr(settings, "EMAIL_HOST_PASSWORD", ""),
        getattr(settings, "EMAIL_API_KEY", ""),
        getattr(settings, "INBOUND_WEBHOOK_SECRET", ""),
        getattr(settings, "EMAIL_EVENTS_SECRET", ""),
        getattr(settings, "THREAD_TOKEN_SECRET", ""),
    ]
    return [v for v in values if v and len(v) >= 4]


def scrub(text: str) -> str:
    """Remove credentials (and anything that looks like an API key or bearer token) from text."""
    out = str(text or "")
    for secret in _secrets():
        out = out.replace(secret, "***")
    out = re.sub(r"(?i)(bearer|api[-_ ]?key|password)[\s:=\"']+\S+", r"\1 ***", out)
    out = re.sub(r"\b(xkeysib|re)_[A-Za-z0-9_\-]{8,}", "***", out)
    return out[:300]


def allowlist() -> list[str]:
    raw = getattr(settings, "EMAIL_ALLOWLIST", "") or ""
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def _allowed(address: str) -> bool:
    entries = allowlist()
    if not entries:
        return True
    address = address.lower()
    domain = "@" + address.partition("@")[2]
    return any(entry == address or (entry.startswith("@") and entry == domain) for entry in entries)


def is_reserved(address: str) -> bool:
    """Reserved, fake or seeded demo domains: these never leave the outbox."""
    domain = (address or "").strip().lower().rpartition("@")[2].rstrip(".")
    return not domain or domain in RESERVED_DOMAINS or domain.endswith(RESERVED_SUFFIXES)


def hold_reason(email: EmailOutbox, now=None) -> str:
    """Why a real provider must not send this email now ("" means it may go). Reserved addresses
    and the allowlist keep it in the outbox for good; the limits in LIMIT_WAIT only delay it."""
    now = now or timezone.now()
    address = email.to_email.lower()
    from .models import EmailSuppression, SuppressionReason

    if EmailSuppression.objects.filter(
        address__iexact=address, reason=SuppressionReason.HARD_BOUNCE
    ).exists():
        return "Address bounced: undeliverable"  # D-178: the provider reported a hard bounce
    if is_reserved(address):
        return "Reserved demo address: never sent"
    if not _allowed(address):
        return "Not on EMAIL_ALLOWLIST"
    real = EmailOutbox.objects.filter(status=EmailStatus.SENT).exclude(provider__in=("console", "simulated"))
    hour_ago, day_ago = now - timedelta(hours=1), now - timedelta(days=1)
    if (
        real.filter(to_email__iexact=address, sent_at__gte=hour_ago).count()
        >= settings.EMAIL_MAX_PER_RECIPIENT_PER_HOUR
    ):
        return "Limit reached for this recipient this hour"
    if real.filter(sent_at__gte=hour_ago).count() >= settings.EMAIL_MAX_PER_HOUR:
        return "Hourly email limit reached"
    if real.filter(sent_at__gte=day_ago).count() >= settings.EMAIL_DAILY_CAP:
        return "Daily email cap reached"
    return ""


# ---------------------------------------------------------------- providers
def _from_header() -> tuple[str, str]:
    return settings.EMAIL_FROM_NAME, settings.EMAIL_FROM_ADDRESS


def reply_to() -> str:
    """EMAIL_REPLY_TO, else the author email in shared/brand.json."""
    if getattr(settings, "EMAIL_REPLY_TO", ""):
        return settings.EMAIL_REPLY_TO
    from core.brand import get_brand

    return (get_brand().get("author") or {}).get("email", "") or settings.EMAIL_FROM_ADDRESS


def send_smtp(email: EmailOutbox) -> None:
    if not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD):
        raise EmailConfigError("SMTP needs EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in the environment.")
    name, address = _from_header()
    conn = get_connection(
        "django.core.mail.backends.smtp.EmailBackend",
        host=settings.EMAIL_HOST,
        port=settings.EMAIL_PORT,
        username=settings.EMAIL_HOST_USER,
        password=settings.EMAIL_HOST_PASSWORD,
        use_tls=settings.EMAIL_USE_TLS,
        timeout=settings.EMAIL_TIMEOUT,
    )
    message = EmailMultiAlternatives(
        subject=email.subject,
        body=email.body,
        from_email=f"{name} <{address}>",
        to=[email.to_email],
        reply_to=[email.reply_to_address or reply_to()],
        connection=conn,
    )
    if email.html_body:
        message.attach_alternative(email.html_body, "text/html")
    if email.attachment_name:
        message.attach(email.attachment_name, email.attachment, email.attachment_type or "text/plain")
    message.send(fail_silently=False)


def _api_payload(email: EmailOutbox, api: str) -> dict:
    name, address = _from_header()
    if api == "brevo":
        payload = {
            "sender": {"name": name, "email": address},
            "replyTo": {"email": email.reply_to_address or reply_to()},
            "to": [{"email": email.to_email}],
            "subject": email.subject,
            "textContent": email.body,
            "htmlContent": email.html_body or None,
        }
        if email.attachment_name:
            import base64

            payload["attachment"] = [
                {
                    "name": email.attachment_name,
                    "content": base64.b64encode(email.attachment.encode()).decode(),
                }
            ]
        return {k: v for k, v in payload.items() if v is not None}
    payload = {
        "from": f"{name} <{address}>",
        "reply_to": email.reply_to_address or reply_to(),
        "to": [email.to_email],
        "subject": email.subject,
        "text": email.body,
        "html": email.html_body or None,
    }
    if email.attachment_name:
        import base64

        payload["attachments"] = [
            {
                "filename": email.attachment_name,
                "content": base64.b64encode(email.attachment.encode()).decode(),
            }
        ]
    return {k: v for k, v in payload.items() if v is not None}


def send_api(email: EmailOutbox) -> str:
    """Send through the API; returns the provider's message id ("" if it gave none)."""
    api = (settings.EMAIL_API_PROVIDER or "").strip().lower()
    if api not in API_PROVIDERS or not settings.EMAIL_API_KEY:
        raise EmailConfigError(
            "The API provider needs EMAIL_API_PROVIDER (brevo or resend) and EMAIL_API_KEY."
        )
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api == "brevo":
        headers["api-key"] = settings.EMAIL_API_KEY
    else:
        headers["Authorization"] = f"Bearer {settings.EMAIL_API_KEY}"
    request = urllib.request.Request(  # noqa: S310 - fixed https URL from API_URLS
        API_URLS[api], data=json.dumps(_api_payload(email, api)).encode(), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.EMAIL_TIMEOUT) as response:  # noqa: S310 - fixed https URL
            if response.status >= 300:
                raise RuntimeError(f"Email API answered {response.status}")
            # The provider's message id is optional (it only links later delivery events).
            try:
                read = getattr(response, "read", None)
                answer = json.loads((read() if read else b"") or b"{}")
            except (ValueError, TypeError):
                answer = {}
            if not isinstance(answer, dict):
                answer = {}
            return str(answer.get("messageId") or answer.get("id") or "")[:200]
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Email API answered {exc.code}") from None


def _sender(name: str):
    # Looked up at call time (not a dict built at import) so tests can replace a provider.
    return {"smtp": send_smtp, "api": send_api}[name]


# ---------------------------------------------------------------- delivery
def _claim(email_id, from_tick: bool, now) -> EmailOutbox | None:
    """Take a short lease so the send thread and the tick never send the same email twice.
    The first send right after writing goes at once; the tick only takes emails that are due."""
    with transaction.atomic():
        email = EmailOutbox.objects.select_for_update().filter(pk=email_id, status=EmailStatus.QUEUED).first()
        if email is None or (from_tick and email.next_attempt_at and email.next_attempt_at > now):
            return None
        email.next_attempt_at = now + LEASE
        email.save(update_fields=["next_attempt_at"])
        return email


def deliver(email_id, *, from_tick: bool = False, now=None) -> str:
    """Send one queued email with the configured provider. Returns the new status ("" if
    someone else is already sending it or it is not due)."""
    name = provider()
    now = now or timezone.now()
    email = _claim(email_id, from_tick, now)
    if email is None:
        return ""
    if name == "console":
        log.info(
            "email %s kind=%s to=%s subject=%r (console: not sent)",
            email.pk,
            email.kind,
            mask(email.to_email),
            email.subject,
        )
        _finish(email, EmailStatus.SENT, provider="console", sent_at=now)
        return EmailStatus.SENT
    reason = hold_reason(email, now)
    if reason in LIMIT_WAIT:
        log.info("email %s waiting: %s", email.pk, reason)
        _finish(
            email,
            EmailStatus.QUEUED,
            provider=name,
            hold_reason=f"Waiting: {reason}",
            next_attempt_at=now + LIMIT_WAIT[reason],
        )
        return EmailStatus.QUEUED
    if reason:
        log.info("email %s held: %s", email.pk, reason)
        _finish(email, EmailStatus.HELD, provider=name, hold_reason=reason)
        return EmailStatus.HELD
    try:
        message_id = _sender(name)(email)
    except Exception as exc:  # any provider error: record it (scrubbed) and back off
        attempts = email.attempts + 1
        error = scrub(f"{type(exc).__name__}: {exc}")
        log.warning("email %s attempt %s failed: %s", email.pk, attempts, error)
        if attempts >= settings.EMAIL_MAX_ATTEMPTS or isinstance(exc, EmailConfigError):
            _finish(email, EmailStatus.FAILED, provider=name, attempts=attempts, last_error=error)
            return EmailStatus.FAILED
        delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
        _finish(
            email,
            EmailStatus.QUEUED,
            provider=name,
            attempts=attempts,
            last_error=error,
            next_attempt_at=now + timedelta(minutes=delay),
        )
        return EmailStatus.QUEUED
    log.info("email %s kind=%s sent to %s via %s", email.pk, email.kind, mask(email.to_email), name)
    _finish(
        email,
        EmailStatus.SENT,
        provider=name,
        attempts=email.attempts + 1,
        sent_at=now,
        last_error="",
        hold_reason="",
        provider_message_id=message_id if isinstance(message_id, str) else "",
    )
    return EmailStatus.SENT


def retry_failed(email: EmailOutbox) -> str:
    """Admin "Retry" on a failed email (D-175): queue it again with a fresh set of attempts and send
    it now. Held emails (demo addresses, allowlist) stay held; only failed ones can be retried."""
    if email.status != EmailStatus.FAILED:
        raise ValueError("Only failed emails can be retried.")
    EmailOutbox.objects.filter(pk=email.pk, status=EmailStatus.FAILED).update(
        status=EmailStatus.QUEUED, attempts=0, last_error="", next_attempt_at=None
    )
    return deliver(email.pk)


def _finish(email: EmailOutbox, status: str, **fields) -> None:
    fields.setdefault("next_attempt_at", None)
    EmailOutbox.objects.filter(pk=email.pk).update(status=status, **fields)


def _deliver_in_thread(email_id) -> None:
    def run():
        try:
            deliver(email_id)
        except Exception:  # the tick retries anything left queued
            log.exception("email %s delivery thread failed", email_id)
        finally:
            close_old_connections()
            connection.close()

    threading.Thread(target=run, name=f"email-{email_id}", daemon=True).start()


def schedule(email: EmailOutbox) -> None:
    """Called right after an email is written to the outbox."""
    name = provider()
    if name == "console":
        transaction.on_commit(lambda: deliver(email.pk))
    else:
        transaction.on_commit(lambda: _deliver_in_thread(email.pk))


def retry_due(now=None, limit: int = 50) -> int:
    """Tick: send queued emails whose next attempt is due (failed attempts and lost threads)."""
    now = now or timezone.now()
    due = list(
        EmailOutbox.objects.filter(status=EmailStatus.QUEUED, next_attempt_at__lte=now)
        .order_by("next_attempt_at")
        .values_list("pk", flat=True)[:limit]
    )
    return sum(1 for pk in due if deliver(pk, from_tick=True, now=now))


def status_counts() -> dict:
    from django.db.models import Count

    rows = EmailOutbox.objects.values("status").annotate(n=Count("pk"))
    return {row["status"]: row["n"] for row in rows}


# ---------------------------------------------------------------- configuration report
def config_report() -> dict:
    """What the delivery setup looks like, for send_test_email and the admin Email log. Only "set" or
    "missing" for credentials, never a value; the allowlist is reported as a count."""
    name = provider()
    user = getattr(settings, "EMAIL_HOST_USER", "") or ""
    from_address = getattr(settings, "EMAIL_FROM_ADDRESS", "") or ""
    report = {
        "env_file_loaded": bool(getattr(settings, "ENV_FILE_LOADED", False)),
        "provider": name,
        "allowlist_count": len(allowlist()),
        "dev_worker": bool(getattr(settings, "EMAIL_DEV_WORKER", False)),
        "warnings": [],
    }
    if name == "smtp":
        report.update(
            {
                "host": settings.EMAIL_HOST,
                "port": settings.EMAIL_PORT,
                "tls": bool(settings.EMAIL_USE_TLS),
                "host_user": "set" if user else "missing",
                "host_password": "set" if getattr(settings, "EMAIL_HOST_PASSWORD", "") else "missing",
                "from_matches_account": from_address.lower() == user.lower(),
            }
        )
        if user and from_address.lower() != user.lower():
            report["warnings"].append(
                "EMAIL_FROM differs from EMAIL_HOST_USER: Gmail replaces the sender with the account "
                "address or marks the email as spam. Leave EMAIL_FROM empty."
            )
        if settings.EMAIL_PORT == 587 and not settings.EMAIL_USE_TLS:
            report["warnings"].append("Port 587 needs EMAIL_USE_TLS=true.")
    elif name == "api":
        report["api_provider"] = settings.EMAIL_API_PROVIDER or "missing"
        report["api_key"] = "set" if settings.EMAIL_API_KEY else "missing"
    if report["allowlist_count"]:
        report["warnings"].append(
            f"EMAIL_ALLOWLIST is set: only {report['allowlist_count']} address(es) or domain(s) receive "
            "real email; everyone else's emails are held. Remove the line from backend\\.env to email "
            "all real users."
        )
    if name == "console":
        report["warnings"].append("EMAIL_PROVIDER is console: emails are logged here but nothing is sent.")
    return report


# ---------------------------------------------------------------- local development worker
_worker_started = False


def start_dev_worker() -> bool:
    """Local development has no cron calling the tick, so emails that are queued (a retry after a
    failure, one waiting for a rate-limit window, one whose send thread died in a restart) would wait
    for ever. `runserver` calls this once (notifications.apps) to send them every
    EMAIL_WORKER_SECONDS. Returns False when it is off or already running."""
    global _worker_started
    if _worker_started or not getattr(settings, "EMAIL_DEV_WORKER", False):
        return False
    _worker_started = True
    seconds = max(5, int(getattr(settings, "EMAIL_WORKER_SECONDS", 30)))

    def loop():
        import time

        time.sleep(3)  # let the server finish starting
        while True:
            try:
                sent = retry_due()
                if sent:
                    log.info("email worker: %s queued email(s) processed", sent)
            except Exception:  # never let the worker die; the next round tries again
                log.exception("email worker round failed")
            finally:
                close_old_connections()
                connection.close()
            time.sleep(seconds)

    threading.Thread(target=loop, name="email-dev-worker", daemon=True).start()
    log.info("email worker: sending queued emails every %s s (EMAIL_DEV_WORKER)", seconds)
    return True
