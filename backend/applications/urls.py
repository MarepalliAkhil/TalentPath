from django.urls import path

from . import apply_chat_views as chat_views
from . import views

urlpatterns = [
    path("apply-chat/start", chat_views.StartView.as_view(), name="apply-chat-start"),
    path("apply-chat/verify", chat_views.VerifyView.as_view(), name="apply-chat-verify"),
    path("apply-chat/account", chat_views.AccountView.as_view(), name="apply-chat-account"),
    path("apply-chat/jobs/<slug:slug>", chat_views.ChatView.as_view(), name="apply-chat"),
    path("apply-chat/jobs/<slug:slug>/message", chat_views.MessageView.as_view(), name="apply-chat-message"),
    path("apply-chat/jobs/<slug:slug>/resume", chat_views.ResumeView.as_view(), name="apply-chat-resume"),
    path("apply-chat/jobs/<slug:slug>/submit", chat_views.SubmitView.as_view(), name="apply-chat-submit"),
    path("apply-chat/jobs/<slug:slug>/later", chat_views.LaterView.as_view(), name="apply-chat-later"),
    path(
        "apply-chat/jobs/<slug:slug>/transcript",
        chat_views.TranscriptView.as_view(),
        name="apply-chat-transcript",
    ),
    path("applications", views.ApplicationListCreateView.as_view(), name="applications"),
    path("applications/<uuid:pk>", views.ApplicationDetailView.as_view(), name="application-detail"),
    path("applications/drafts/<slug:slug>", views.ApplicationDraftView.as_view(), name="application-draft"),
    path(
        "applications/<uuid:pk>/withdraw",
        views.ApplicationWithdrawView.as_view(),
        name="application-withdraw",
    ),
    path(
        "applications/<uuid:pk>/status",
        views.ApplicationStatusView.as_view(),
        name="application-status",
    ),
    path("applications/<uuid:pk>/reveal", views.RevealView.as_view(), name="application-reveal"),
    path("applications/<uuid:pk>/notes", views.NotesView.as_view(), name="application-notes"),
    path(
        "applications/<uuid:pk>/resume",
        views.ResumeDownloadView.as_view(),
        name="application-resume",
    ),
    path("dashboard/summary", views.DashboardSummaryView.as_view(), name="dashboard-summary"),
]
