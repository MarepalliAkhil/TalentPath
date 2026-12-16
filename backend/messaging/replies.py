"""D-175, D-178: email replies to a thread.

Reply address: every message email to a thread member carries Reply-To
reply+<token>@INBOUND_DOMAIN. The token is a random key kept on that member (it names no thread,
person or id) followed by an HMAC-SHA256 signature of it keyed with THREAD_TOKEN_SECRET (80 bits,
compared in constant time). An address cannot be guessed or changed to post into another thread,
and a reply is accepted only from that member's own email address.

Inbound parsing is on when INBOUND_DOMAIN, INBOUND_WEBHOOK_SECRET and THREAD_TOKEN_SECRET are all
set. Without them (the fallback) emails come from the no-reply sender and the "Reply in
TalentPath" button is how people answer (candidates from their own account).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from email.utils import parseaddr

from django.conf import settings

TOKEN_RE = re.compile(r"^reply\+([0-9a-f]{20})([0-9a-f]{20})$")

# What an emailed attachment may be; accepted files are stored like other uploads (encrypted).
ALLOWED_TYPES = {
    "application/pdf": "PDF",
    "image/png": "PNG image",
    "image/jpeg": "JPEG image",
    "text/plain": "Text",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word document",
}
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENTS = 3
MAX_BODY = 5000
MAX_RAW = 20000


def inbound_domain() -> str:
    return (getattr(settings, "INBOUND_DOMAIN", "") or "").strip().lower().lstrip("@")


def _token_secret() -> str:
    return getattr(settings, "THREAD_TOKEN_SECRET", "") or ""


def inbound_enabled() -> bool:
    return bool(inbound_domain() and getattr(settings, "INBOUND_WEBHOOK_SECRET", "") and _token_secret())


def _sign(key: str) -> str:
    return hmac.new(_token_secret().encode(), f"reply:{key}".encode(), hashlib.sha256).hexdigest()[:20]


def member_key(member) -> str:
    """The member's random reply key (made on first use)."""
    if not member.reply_key:
        from .models import Participant

        key = secrets.token_hex(10)
        Participant.objects.filter(pk=member.pk, reply_key__isnull=True).update(reply_key=key)
        member.reply_key = Participant.objects.values_list("reply_key", flat=True).get(pk=member.pk)
    return member.reply_key


def reply_address(member) -> str:
    """The signed Reply-To for one thread member ("" in the fallback mode)."""
    if not inbound_enabled():
        return ""
    key = member_key(member)
    return f"reply+{key}{_sign(key)}@{inbound_domain()}"


def key_from_address(address: str) -> str | None:
    """The member's reply key inside a reply address, if its signature and domain are right."""
    if not inbound_enabled():
        return None
    _, addr = parseaddr(address or "")
    local, _, domain = addr.lower().partition("@")
    if domain != inbound_domain():
        return None
    match = TOKEN_RE.match(local)
    if not match:
        return None
    key, signature = match.groups()
    if not hmac.compare_digest(signature, _sign(key)):
        return None
    return key


# ---------------------------------------------------------------- the reply text
QUOTE_HEADERS = [
    re.compile(r"^\s*On .{3,200}wrote:\s*$", re.I),  # Gmail, Apple Mail
    re.compile(r"^\s*On .{3,120}$", re.I),  # Gmail wraps "On ... <x@y>" and "wrote:" onto two lines
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.I),  # Outlook
    re.compile(r"^\s*_{8,}\s*$"),  # Outlook web separator
    re.compile(r"^\s*From:\s.+$", re.I),  # Outlook header block
    re.compile(r"^\s*Sent from my \w+", re.I),  # phone signatures
    re.compile(r"^\s*Get Outlook for \w+", re.I),
]
SIGNATURE_MARK = re.compile(r"^--\s*$")


def strip_reply(text: str) -> str:
    """Only what the person wrote: drop quoted history (lines starting with ">" and everything after
    a "On ... wrote:" / "Original Message" / "From:" header) and a signature after "-- "."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept: list[str] = []
    for i, line in enumerate(lines):
        if SIGNATURE_MARK.match(line):
            break
        if line.lstrip().startswith(">"):
            break
        header = QUOTE_HEADERS[1]
        if any(p.match(line) for p in QUOTE_HEADERS if p is not header):
            break
        # "On Mon, 14 Dec ... <a@b.c>" followed by "wrote:" on the next line
        if header.match(line) and i + 1 < len(lines) and lines[i + 1].strip().lower().endswith("wrote:"):
            break
        kept.append(line.rstrip())
    out = "\n".join(kept).strip()
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out[:MAX_BODY]


def check_attachment(index: int, name: str, ctype: str, size: int) -> str:
    """Why an attachment is not accepted ("" when it is)."""
    if index >= MAX_ATTACHMENTS:
        return f"Only {MAX_ATTACHMENTS} attachments are accepted per reply."
    if ctype not in ALLOWED_TYPES:
        return "This file type is not accepted (PDF, PNG, JPEG, text or Word only)."
    if size <= 0 or size > MAX_ATTACHMENT_BYTES:
        return "Files must be under 5 MB."
    return ""


def html_to_text(html_body: str) -> str:
    from html import unescape

    text = re.sub(r"(?is)<(script|style).*?</\1>", "", html_body or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return unescape(text)
