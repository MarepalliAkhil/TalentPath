from django.urls import path

from .contact import ContactView
from .views import AuditListView, DemoDataView, NightlyView, PingView, TickView

urlpatterns = [
    path("ping", PingView.as_view(), name="ping"),
    path("contact", ContactView.as_view(), name="contact"),
    path("internal/tick", TickView.as_view(), name="internal-tick"),
    path("audit", AuditListView.as_view(), name="audit"),
    path("internal/nightly", NightlyView.as_view(), name="internal-nightly"),
    path("admin/demo-data", DemoDataView.as_view(), name="admin-demo-data"),
]
