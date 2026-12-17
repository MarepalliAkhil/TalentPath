from django.urls import path

from . import views

urlpatterns = [
    path("notifications", views.NotificationListView.as_view(), name="notifications"),
    path(
        "notifications/read-all",
        views.NotificationReadAllView.as_view(),
        name="notifications-read-all",
    ),
    path("notifications/test", views.TestNotificationView.as_view(), name="notifications-test"),
    path("notifications/release", views.NotificationReleaseView.as_view(), name="notifications-release"),
    path(
        "notifications/<uuid:pk>/read",
        views.NotificationReadView.as_view(),
        name="notification-read",
    ),
    path("realtime/ticket", views.RealtimeTicketView.as_view(), name="realtime-ticket"),
    path("outbox", views.OutboxView.as_view(), name="outbox"),
    path("outbox/previews", views.OutboxPreviewView.as_view(), name="outbox-previews"),
    path("email/activity", views.EmailActivityView.as_view(), name="email-activity"),
    path("demo/inbox", views.DemoInboxView.as_view(), name="demo-inbox"),
]
