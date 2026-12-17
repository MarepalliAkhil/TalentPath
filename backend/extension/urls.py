from django.urls import path

from . import views

urlpatterns = [
    path("ext/devices", views.DevicesView.as_view(), name="ext-devices"),
    path("ext/devices/pair-code", views.PairCodeView.as_view(), name="ext-pair-code"),
    path("ext/devices/<uuid:pk>/revoke", views.RevokeDeviceView.as_view(), name="ext-revoke"),
    path("ext/pair", views.PairView.as_view(), name="ext-pair"),
    path("ext/summary", views.SummaryView.as_view(), name="ext-summary"),
    path("ext/notifications/read", views.NotificationsReadView.as_view(), name="ext-notifications-read"),
    path("ext/actions", views.ActionsView.as_view(), name="ext-actions"),
    path("ext/actions/<str:kind>/<str:pk>", views.ActionView.as_view(), name="ext-action"),
    path("ext/leads", views.LeadsView.as_view(), name="ext-leads"),
    path("ext/leads/<uuid:pk>", views.LeadView.as_view(), name="ext-lead"),
    path("ext/leads/<uuid:pk>/invite", views.LeadInviteView.as_view(), name="ext-lead-invite"),
    path("ext/preferences", views.PreferencesView.as_view(), name="ext-preferences"),
    path("ext/test-notification", views.TestNotificationView.as_view(), name="ext-test-notification"),
    path("ext/card", views.DashboardCardView.as_view(), name="ext-card"),
    path("ext/renew", views.RenewView.as_view(), name="ext-renew"),
    path("ext/signout", views.SignOutView.as_view(), name="ext-signout"),
]
