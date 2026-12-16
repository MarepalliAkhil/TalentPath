"""D-175: device-token authentication for the browser extension.

Only views that mix in `ExtensionAccess` accept a token; every other view ignores the header, so a
token can never reach user management, payroll finalisation or role changes. On those views the
token passes through the same policy (shared/policy.json) and the same scoped services as the
website, plus the token's own scopes and the FORBIDDEN list below.
"""

from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import BasePermission

from core.auth import SAFE_METHODS, CookieJWTAuthentication, enforce_csrf
from core.permissions import PolicyPermission, resolve_action

from . import tokens
from .models import DeviceToken

# Website actions a device token may never perform, even if a view were wired to one by mistake
# (tests check every token-enabled view against this list).
FORBIDDEN_ACTIONS = frozenset(
    {
        "users.list",
        "users.read",
        "users.create",
        "users.update",
        "people.assign_manager",
        "people.settings",
        "people.resend_invite",
        "people.exit",
        "payroll.finalise",
        "payroll.corrections",
        "payroll.approve",
        "payroll.pay",
        "payroll.review",
        "payroll.config",
        "people.hiring_record_grant",
        "ai.usage",
        "org.manage",
        "ai.settings",
        "admin.demo_reset",
        "leave.adjust",
        "ext.devices",  # pairing and revoking other devices happen on the website only
        "profile.password",
    }
)


def bearer(request) -> str:
    header = request.META.get("HTTP_AUTHORIZATION", "")
    kind, _, value = header.partition(" ")
    return value.strip() if kind.lower() == "bearer" else ""


class DeviceTokenAuthentication(BaseAuthentication):
    def authenticate(self, request):
        raw = bearer(request)
        if not raw:
            return None
        token = tokens.find(raw)
        if token is None or not token.user.is_active or not tokens.can_pair(token.user):
            raise exceptions.AuthenticationFailed("This device is no longer connected. Pair it again.")
        tokens.touch(token, request)
        return token.user, token

    def authenticate_header(self, request):
        return 'Bearer realm="talentpath-extension"'


class DeviceScopePermission(BasePermission):
    """For token requests: the view must name a scope the token holds, and its policy action must
    not be one a token may never perform. Cookie (website) requests are not affected."""

    message = "This device is not allowed to do that."

    def has_permission(self, request, view) -> bool:
        if not isinstance(getattr(request, "auth", None), DeviceToken):
            return True
        scope = getattr(view, "device_scope", None)
        action = resolve_action(view, request.method)
        if not scope or action in FORBIDDEN_ACTIONS:
            return False
        return scope == "*" or scope in (request.auth.scopes or [])


class ExtensionAccess:
    """Mix in before PolicyAPIView: the view also accepts a device token (Authorization: Bearer).

    With a bearer header the request is authenticated by the token only (cookies are ignored), so
    CSRF does not apply: a page cannot add that header to a cross-site request, and CORS answers
    only the extension's own origin (extension.middleware).
    """

    authentication_classes = [DeviceTokenAuthentication, CookieJWTAuthentication]
    permission_classes = [PolicyPermission, DeviceScopePermission]
    device_scope: str | None = None

    def initial(self, request, *args, **kwargs):
        from rest_framework.views import APIView

        if bearer(request):
            APIView.initial(self, request, *args, **kwargs)
            return
        if getattr(self, "enforce_csrf", True) and request.method not in SAFE_METHODS:
            enforce_csrf(request)
        APIView.initial(self, request, *args, **kwargs)


def via(request) -> str:
    return "extension" if isinstance(getattr(request, "auth", None), DeviceToken) else "website"
