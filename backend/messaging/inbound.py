"""D-178: inbound email adapters. Each provider posts replies in its own format; an adapter turns
that into InboundEmail objects. Brevo (inbound parsing webhook) is built in; another provider is one
more class with `parse()` added to ADAPTERS and chosen with INBOUND_PROVIDER.

Brevo: https://developers.brevo.com/docs/inbound-parse-webhooks. The payload is {"items": [...]},
each item with From, To, Recipients, RawTextBody, RawHtmlBody, ExtractedMarkdownMessage and
Attachments [{Name, ContentType, ContentLength, DownloadToken}]. Attachment files are fetched
from Brevo's API with EMAIL_API_KEY (only for accepted types and sizes).
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from django.conf import settings

log = logging.getLogger(__name__)


@dataclass
class InboundAttachment:
    name: str
    content_type: str
    size: int
    fetch: Callable[[], bytes]


@dataclass
class InboundEmail:
    sender: str
    recipients: list[str]
    text: str  # the reply as the provider extracted it (may still hold quoted history)
    raw_text: str  # the full plain text, kept for reference
    attachments: list[InboundAttachment] = field(default_factory=list)


class InboundAdapter:
    name = ""

    def parse(self, payload) -> list[InboundEmail]:  # pragma: no cover - interface
        raise NotImplementedError


class BrevoInbound(InboundAdapter):
    name = "brevo"
    ATTACHMENT_URL = "https://api.brevo.com/v3/inbound/attachments/{token}"

    def parse(self, payload) -> list[InboundEmail]:
        from .replies import html_to_text

        items = payload.get("items") if isinstance(payload, dict) and "items" in payload else payload
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            raise ValueError("Unexpected payload.")
        out = []
        for item in items[:50]:
            if not isinstance(item, dict):
                continue
            sender = str(((item.get("From") or {}).get("Address")) or "").strip().lower()
            recipients = [
                str((r or {}).get("Address") or "") for r in item.get("To") or [] if isinstance(r, dict)
            ]
            recipients += [str(r) for r in item.get("Recipients") or []]
            raw = str(item.get("RawTextBody") or "") or html_to_text(str(item.get("RawHtmlBody") or ""))
            text = str(item.get("ExtractedMarkdownMessage") or "") or raw
            out.append(
                InboundEmail(
                    sender=sender,
                    recipients=recipients,
                    text=text,
                    raw_text=raw,
                    attachments=[
                        self._attachment(a) for a in item.get("Attachments") or [] if isinstance(a, dict)
                    ],
                )
            )
        return out

    def _attachment(self, item: dict) -> InboundAttachment:
        try:
            size = int(item.get("ContentLength") or item.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        inline = item.get("Content") or item.get("content")
        token = str(item.get("DownloadToken") or "")

        def fetch() -> bytes:
            if inline:
                return base64.b64decode(inline)
            return self._download(token)

        return InboundAttachment(
            name=str(item.get("Name") or item.get("name") or "attachment")[:120],
            content_type=str(item.get("ContentType") or item.get("content_type") or "")
            .split(";")[0]
            .strip()
            .lower(),
            size=size,
            fetch=fetch,
        )

    def _download(self, token: str) -> bytes:
        if not token or not settings.EMAIL_API_KEY:
            raise RuntimeError("No download token or EMAIL_API_KEY for the attachment.")
        request = urllib.request.Request(  # noqa: S310 - fixed https URL
            self.ATTACHMENT_URL.format(token=urllib.request.quote(token, safe="")),
            headers={"api-key": settings.EMAIL_API_KEY, "Accept": "application/octet-stream"},
        )
        with urllib.request.urlopen(request, timeout=settings.EMAIL_TIMEOUT) as response:  # noqa: S310
            return response.read(6 * 1024 * 1024)


ADAPTERS: dict[str, type[InboundAdapter]] = {"brevo": BrevoInbound}


def adapter() -> InboundAdapter:
    name = (getattr(settings, "INBOUND_PROVIDER", "") or "brevo").lower()
    return ADAPTERS.get(name, BrevoInbound)()


def parse_body(body: bytes) -> list[InboundEmail]:
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise ValueError("Send JSON.") from None
    return adapter().parse(payload)
