"""D-175: the browser extension's API (/api/ext/) and the profile's Connected devices.

Website (cookie, CSRF): list devices, make a pairing code, revoke a device.
Extension (device token; ExtensionAccess): exchange a code, summary for the badge, notifications,
quick actions, sourcing leads, sign out. Messages are the shared /api/messages endpoints.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from core.audit import audit
from core.confirm import require_confirm
from core.views import PolicyAPIView
from notifications import quiet
from notifications.models import Notification
from notifications.views import notification_dict

from . import actions, leads, tokens
from .auth import ExtensionAccess, via
from .models import DeviceToken, LeadStatus

POLL_SECONDS = 60


# ---------------------------------------------------------------- website: Connected devices
class DevicesView(PolicyAPIView):
    """GET /api/ext/devices: my connected devices (active first, then the last few revoked)."""

    policy_action = "ext.devices"

    def get(self, request):
        rows = DeviceToken.objects.filter(user=request.user).order_by("revoked_at", "-created_at")[:20]
        return Response({"results": [tokens.device_dict(t) for t in rows], "max_devices": tokens.MAX_DEVICES})


class PairCodeView(PolicyAPIView):
    """POST /api/ext/devices/pair-code: a 6-digit code for the extension, valid for 5 minutes."""

    policy_action = "ext.devices"

    def post(self, request):
        code, row = tokens.new_code(request.user, request)
        return Response(
            {"code": code, "expires_at": row.expires_at.isoformat(), "minutes": tokens.CODE_MINUTES},
            status=201,
        )


class RevokeDeviceView(PolicyAPIView):
    """POST /api/ext/devices/<id>/revoke {confirm: true}: the device stops working at once."""

    policy_action = "ext.devices"

    def post(self, request, pk):
        token = get_object_or_404(DeviceToken, pk=pk, user=request.user)
        require_confirm(request)
        tokens.revoke(token, request.user, request, via="profile")
        return Response(tokens.device_dict(token))


# ---------------------------------------------------------------- extension
class PairView(PolicyAPIView):
    """POST /api/ext/pair {code, name}: the code is the credential (no session, no cookies)."""

    policy_action = "ext.pair"
    authentication_classes = []
    enforce_csrf = False
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ext_pair"

    def post(self, request):
        raw, token = tokens.exchange(
            str(request.data.get("code") or ""), str(request.data.get("name") or ""), request
        )
        user = token.user
        return Response(
            {
                "token": raw,  # shown once; the server keeps only a hash
                "device": tokens.device_dict(token),
                "user": {"name": user.full_name, "role": user.role, "role_label": user.get_role_display()},
            },
            status=201,
        )


class SummaryView(ExtensionAccess, PolicyAPIView):
    """GET /api/ext/summary: everything the badge and the notification poll need, kept small."""

    policy_action = "ext.summary"
    device_scope = "notifications"

    def get(self, request):
        user = request.user
        unread = Notification.objects.filter(user=user, read_at__isnull=True)
        latest = Notification.objects.filter(user=user).order_by("-created_at")[:15]
        token = request.auth if isinstance(request.auth, DeviceToken) else None
        scopes = token.scopes if token else ["notifications", "actions", "messages"]
        counts = {"unread": unread.count(), "actions": 0, "messages": 0}
        if "actions" in scopes:
            counts["actions"] = actions.count_for(user)
        if "messages" in scopes:
            from messaging.services import unread_thread_count

            counts["messages"] = unread_thread_count(user)
        conf = quiet.settings_for(user)
        now = timezone.now()
        return Response(
            {
                "user": {"name": user.full_name, "role": user.role, "role_label": user.get_role_display()},
                "counts": counts,
                "badge": counts["unread"] + counts["messages"],
                "notifications": [
                    {
                        **notification_dict(n),
                        "group": quiet.group_for(n.kind),
                        "essential": quiet.is_essential(n.kind),
                    }
                    for n in latest
                ],
                "scopes": scopes,
                "preferences": _prefs_dict(conf, now),
                "device": {"renew_due": bool(token and tokens.renew_due(token, now))},
                "server_time": now.isoformat(),
                "poll_seconds": POLL_SECONDS,
            }
        )


def _prefs_dict(conf: dict, now) -> dict:
    return {
        **{k: conf[k] for k in ("quiet_enabled", "quiet_start", "quiet_end", "digest_time", "time_zone")},
        "desktop_types": conf["desktop_types"],
        "type_labels": quiet.DESKTOP_TYPES,
        "in_quiet_hours": quiet.in_quiet_hours(conf, now),
    }


class PreferencesView(ExtensionAccess, PolicyAPIView):
    """GET/PUT /api/ext/preferences: quiet hours, digest time, time zone and desktop notification types.
    The same settings as the profile's (they also hold the website bell and non-essential emails)."""

    policy_actions = {"GET": "ext.preferences", "PUT": "ext.preferences"}
    device_scope = "notifications"

    def get(self, request):
        return Response(_prefs_dict(quiet.settings_for(request.user), timezone.now()))

    def put(self, request):
        from accounts.models import Profile

        clean = quiet.validate(request.data)
        profile, _ = Profile.objects.get_or_create(user=request.user)
        profile.notification_prefs = {**(profile.notification_prefs or {}), **clean}
        profile.save(update_fields=["notification_prefs", "updated_at"])
        audit(
            request,
            "profile.quiet_hours",
            target=profile,
            via=via(request),
            **{k: clean[k] for k in clean if k != "desktop_types"},
        )
        return Response(_prefs_dict(quiet.settings_for(request.user), timezone.now()))


class RenewView(ExtensionAccess, PolicyAPIView):
    """POST /api/ext/renew: the extension swaps its token for a new one (another 90 days) when it is
    within 14 days of expiring. The old value stops working at once."""

    policy_action = "ext.renew"
    device_scope = "*"

    def post(self, request):
        if not isinstance(request.auth, DeviceToken):
            raise ValidationError({"detail": "Only the extension renews its own token."})
        if not tokens.renew_due(request.auth, timezone.now()):
            return Response({"renewed": False, "device": tokens.device_dict(request.auth)})
        raw = tokens.renew(request.auth, request)
        return Response({"renewed": True, "token": raw, "device": tokens.device_dict(request.auth)})


class NotificationsReadView(ExtensionAccess, PolicyAPIView):
    """POST /api/ext/notifications/read {id} or {all: true}."""

    policy_action = "ext.notifications"
    device_scope = "notifications"

    def post(self, request):
        qs = Notification.objects.filter(user=request.user, read_at__isnull=True)
        if request.data.get("all") is True:
            changed = qs.update(read_at=timezone.now())
        else:
            import uuid

            try:
                pk = uuid.UUID(str(request.data.get("id") or ""))
            except ValueError:
                raise ValidationError({"id": "Send the notification id, or all=true."}) from None
            changed = qs.filter(pk=pk).update(read_at=timezone.now())
        return Response({"marked": changed})


class ActionsView(ExtensionAccess, PolicyAPIView):
    """GET /api/ext/actions: my role's quick actions (the same scope as the website pages)."""

    policy_action = "ext.actions"
    device_scope = "actions"

    def get(self, request):
        return Response({"role": request.user.role, "sections": actions.sections_for(request.user)})


class ActionView(ExtensionAccess, PolicyAPIView):
    """POST /api/ext/actions/<kind>/<id> {action, confirm: true, reason?, note?}."""

    policy_action = "ext.actions"
    device_scope = "actions"

    def post(self, request, kind, pk):
        with transaction.atomic():
            result = actions.perform(request, kind, pk, str(request.data.get("action") or ""))
        return Response(result)


class LeadsView(ExtensionAccess, PolicyAPIView):
    """GET (website or extension) leads I may see, with ?status= and ?job=; POST (extension or
    website) save a page's URL and title with a note and an optional job. Nothing from the page
    itself is read. A URL already saved for that job answers 200 with duplicate=true."""

    policy_actions = {"GET": "leads.list", "POST": "ext.leads"}
    device_scope = "leads"

    def get(self, request):
        qs = leads.visible_leads(request.user)
        status = request.query_params.get("status")
        if status:
            qs = qs.filter(status=status)
        job = request.query_params.get("job")
        if job == "none":
            qs = qs.filter(job__isnull=True)
        elif job:
            import uuid

            try:
                qs = qs.filter(job_id=uuid.UUID(job))
            except ValueError:
                qs = qs.none()
        return Response(
            {
                "results": [leads.lead_dict(lead) for lead in qs[:200]],
                "jobs": [{"id": str(j.pk), "title": j.title} for j in leads.jobs_for(request.user)[:100]],
                "statuses": [{"value": v, "label": label} for v, label in LeadStatus.choices],
            }
        )

    def post(self, request):
        lead, created = leads.save(
            request.user,
            url=str(request.data.get("url") or ""),
            title=str(request.data.get("title") or ""),
            note=str(request.data.get("note") or ""),
            job_id=request.data.get("job") or None,
            request=request,
            via=via(request),
        )
        data = {**leads.lead_dict(lead), "duplicate": not created}
        if not created:
            data["detail"] = "This page is already saved" + (
                f" for {lead.job.title}." if lead.job_id else "."
            )
        return Response(data, status=201 if created else 200)


class LeadView(ExtensionAccess, PolicyAPIView):
    """PATCH /api/ext/leads/<id> {status?, note?}."""

    policy_action = "leads.update"
    device_scope = "leads"

    def patch(self, request, pk):
        lead = get_object_or_404(leads.visible_leads(request.user), pk=pk)
        data = request.data
        leads.update(
            request.user,
            lead,
            status=data.get("status") if "status" in data else None,
            note=data.get("note") if "note" in data else None,
            request=request,
        )
        return Response(leads.lead_dict(lead))


class LeadInviteView(PolicyAPIView):
    """POST /api/ext/leads/<id>/invite {email, confirm: true}: "Invite to apply" (website only)."""

    policy_action = "leads.invite"

    def post(self, request, pk):
        lead = get_object_or_404(leads.visible_leads(request.user), pk=pk)
        require_confirm(request)
        leads.invite(request.user, lead, email=str(request.data.get("email") or ""), request=request)
        return Response(leads.lead_dict(lead))


class SignOutView(ExtensionAccess, PolicyAPIView):
    """POST /api/ext/signout: the extension's Sign out revokes its own token."""

    policy_action = "ext.signout"
    device_scope = "*"

    def post(self, request):
        if not isinstance(request.auth, DeviceToken):
            raise ValidationError({"detail": "Sign out of the extension from the extension."})
        tokens.revoke(request.auth, request.user, request, via="extension")
        return Response({"detail": "Signed out. This device is no longer connected."})


class TestNotificationView(ExtensionAccess, PolicyAPIView):
    """POST /api/ext/test-notification (D-182): the extension's "Send a test notification"."""

    policy_action = "notifications.test"
    device_scope = "notifications"

    def post(self, request):
        from notifications.services import send_test_notification

        note = send_test_notification(request.user, "browser extension")
        return Response({**notification_dict(note), "group": "system", "essential": True}, status=201)


class DashboardCardView(PolicyAPIView):
    """GET/PUT /api/ext/card (D-182): the dashboard's "TalentPath for your browser" card: the
    person's connected browsers (name, approximate browser, last use) and whether they dismissed it
    (kept on the server, so it stays dismissed on every computer). Website only."""

    policy_actions = {"GET": "ext.dashboard_card", "PUT": "ext.dashboard_card"}

    def get(self, request):
        return Response(_card(request.user))

    def put(self, request):
        from accounts.models import Profile

        dismissed = request.data.get("dismissed")
        if not isinstance(dismissed, bool):
            raise ValidationError({"dismissed": "Send true or false."})
        profile, _ = Profile.objects.get_or_create(user=request.user)
        profile.ui_state = {**(profile.ui_state or {}), "extension_card_dismissed": dismissed}
        profile.save(update_fields=["ui_state", "updated_at"])
        return Response(_card(request.user))


def _card(user) -> dict:
    from accounts.models import Profile

    now = timezone.now()
    state = Profile.objects.filter(user=user).values_list("ui_state", flat=True).first() or {}
    devices = DeviceToken.objects.filter(user=user, revoked_at__isnull=True, expires_at__gt=now).order_by(
        "-last_used_at", "-created_at"
    )
    return {
        "dismissed": bool(state.get("extension_card_dismissed")),
        "devices": [
            {
                "name": d.name,
                "browser": d.browser,
                "last_used_at": d.last_used_at.isoformat() if d.last_used_at else None,
            }
            for d in devices[:5]
        ],
    }
