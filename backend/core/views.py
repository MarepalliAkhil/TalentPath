from django.conf import settings
from django.http import HttpResponse
from django.utils.html import escape
from rest_framework.response import Response
from rest_framework.views import APIView

from .auth import SAFE_METHODS, enforce_csrf
from .permissions import PolicyPermission
from .tasks import run_nightly, run_tick
from .utils import IgnoreClientContentNegotiation


class PolicyAPIView(APIView):
    """Base view: policy permission and CSRF on every unsafe method."""

    permission_classes = [PolicyPermission]
    enforce_csrf = True

    def initial(self, request, *args, **kwargs):
        if self.enforce_csrf and request.method not in SAFE_METHODS:
            enforce_csrf(request)
        super().initial(request, *args, **kwargs)


class PingView(PolicyAPIView):
    """Keep-alive and health check. Must not touch the database."""

    policy_action = "system.ping"
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        response = Response({"status": "ok"})
        response["Cache-Control"] = "no-store"
        return response


class InternalView(PolicyAPIView):
    authentication_classes = []
    enforce_csrf = False  # machine-to-machine; protected by the secret header


class TickView(InternalView):
    policy_action = "system.tick"

    def post(self, request):
        return Response(run_tick())


class NightlyView(InternalView):
    policy_action = "system.nightly"

    def post(self, request):
        # The demo reset runs in a background thread so cron-job.org (30-second limit) gets an answer.
        return Response(run_nightly(demo_reset="background"))


class SitemapView(PolicyAPIView):
    policy_action = "seo.sitemap"
    authentication_classes = []
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request):
        from jobs.models import Job

        site = settings.SITE_URL
        rows = [f"<url><loc>{escape(site)}/</loc></url>", f"<url><loc>{escape(site)}/jobs</loc></url>"]
        for slug, updated in Job.objects.public().values_list("slug", "updated_at"):
            rows.append(
                f"<url><loc>{escape(site)}/jobs/{escape(slug)}</loc>"
                f"<lastmod>{updated.date().isoformat()}</lastmod></url>"
            )
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(rows) + "</urlset>"
        )
        return HttpResponse(body, content_type="application/xml; charset=utf-8")


def private_prefixes() -> list[str]:
    """Paths crawlers should skip: the API, every signed-in area in shared/policy.json, one-time links."""
    from .policy import ANONYMOUS, load_policy

    prefixes = {"/api/", "/demo-inbox", "/reset-password", "/schedule/", "/assignment/", "/jobs/*/apply"}
    for route, principals in load_policy()["routes"].items():
        if ANONYMOUS in principals or route.startswith("/jobs/"):
            continue
        prefixes.add("/" + route.strip("/").split("/")[0])
    return sorted(prefixes)


class RobotsView(PolicyAPIView):
    policy_action = "seo.robots"
    authentication_classes = []
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request):
        lines = ["User-agent: *", "Allow: /"]
        lines += [f"Disallow: {prefix}" for prefix in private_prefixes()]
        lines.append(f"Sitemap: {settings.SITE_URL}/sitemap.xml")
        return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


class AuditListView(PolicyAPIView):
    policy_action = "audit.list"

    def get(self, request):
        from .models import AuditLog
        from .utils import paginate

        qs = AuditLog.objects.select_related("actor")
        action = request.query_params.get("action", "").strip()
        if action:
            qs = qs.filter(action__startswith=action)

        def row(entry):
            return {
                "id": str(entry.id),
                "action": entry.action,
                "actor": entry.actor.email if entry.actor else None,
                "target_type": entry.target_type,
                "target_id": entry.target_id,
                "ip_address": entry.ip_address,
                "meta": entry.meta,
                "created_at": entry.created_at.isoformat(),
            }

        return paginate(self, request, qs, row)


class DemoDataView(PolicyAPIView):
    """Demo data prompt: the admin dashboard's Demo data box.

    GET: what demo data exists per area (read-only counts) and whether a reset can be started.
    POST {"confirm": "RESET"}: rebuild the demo data in the background (`seed_demo --reset`). Only demo
    rows change; a reset that would touch a real account is rolled back. Needs DEMO_MODE, and a real
    admin: the shared demo admin cannot reset the data for every other visitor.
    """

    policy_actions = {"GET": "admin.demo_status", "POST": "admin.demo_reset"}

    def _blocked(self, request) -> str:
        from .demo import demo_mode, is_demo_email

        if not demo_mode():
            return "Demo mode is off (DEMO_MODE in backend/.env), so the demo data cannot be reset here."
        if is_demo_email(request.user.email):
            return "The shared demo admin cannot reset the demo data. Sign in with your own admin account."
        return ""

    def get(self, request):
        from seeding.demo_status import demo_status

        from .demo import demo_mode, last_reset

        blocked = self._blocked(request)
        return Response(
            {
                **demo_status(),
                "demo_mode": demo_mode(),
                "can_reset": not blocked,
                "blocked_reason": blocked,
                "reset": last_reset(),
            }
        )

    def post(self, request):
        from .audit import audit
        from .demo import start_demo_reset_in_background

        blocked = self._blocked(request)
        if blocked:
            return Response({"detail": blocked}, status=409)  # allowed by policy, refused by state
        if str(request.data.get("confirm") or "") != "RESET":
            return Response({"confirm": ["Type RESET to confirm."]}, status=400)
        state = start_demo_reset_in_background()
        if state == "started":
            audit(request, "demo.reset_requested")
        return Response({"state": state}, status=202 if state == "started" else 200)
