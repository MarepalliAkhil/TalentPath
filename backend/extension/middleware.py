"""D-175: CORS for the extension API only.

The browser extension calls /api/ext/ (and the message endpoints it shares with the website) from
its own origin, chrome-extension://<id>. Only the IDs in EXTENSION_ID (comma-separated: the Chrome
and the Edge build can differ) are answered; no cookies are allowed (no Allow-Credentials), and
every other path and origin gets no CORS headers at all. EXTENSION_DEV_ID is added only with
DEBUG=true (a developer's unpacked build).
"""

from django.conf import settings
from django.http import HttpResponse

PATHS = ("/api/ext/", "/api/messages")
ALLOW_HEADERS = "Authorization, Content-Type"
ALLOW_METHODS = "GET, POST, OPTIONS"


def allowed_origins() -> set[str]:
    raw = getattr(settings, "EXTENSION_ID", "") or ""
    if getattr(settings, "DEBUG", False):
        # Development only: the ID Chrome gives an unpacked build on the developer's machine.
        raw = f"{raw},{getattr(settings, 'EXTENSION_DEV_ID', '') or ''}"
    ids = [i.strip() for i in raw.split(",") if i.strip()]
    return {f"chrome-extension://{i}" for i in ids} | {f"extension://{i}" for i in ids}


class ExtensionCorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.META.get("HTTP_ORIGIN", "")
        applies = request.path.startswith(PATHS) and origin and origin in allowed_origins()
        if applies and request.method == "OPTIONS" and request.META.get("HTTP_ACCESS_CONTROL_REQUEST_METHOD"):
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)
        if applies:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Headers"] = ALLOW_HEADERS
            response["Access-Control-Allow-Methods"] = ALLOW_METHODS
            response["Access-Control-Max-Age"] = "600"
            response["Vary"] = "Origin"
        return response
