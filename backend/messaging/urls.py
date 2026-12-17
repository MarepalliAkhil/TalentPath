from django.urls import path

from . import views

urlpatterns = [
    path("messages/threads", views.ThreadsView.as_view(), name="message-threads"),
    path("messages/threads/<str:pk>", views.ThreadView.as_view(), name="message-thread"),
    path("messages/recipients", views.RecipientsView.as_view(), name="message-recipients"),
    path("messages/templates", views.TemplatesView.as_view(), name="message-templates"),
    path("messages/attachments/<str:pk>", views.AttachmentView.as_view(), name="message-attachment"),
    path("messages/translate", views.TranslateView.as_view(), name="message-translate"),
    path("messages/rewrite", views.RewriteView.as_view(), name="message-rewrite"),
    path("messages/draft", views.DraftView.as_view(), name="message-draft"),
    path("email/inbound", views.InboundEmailView.as_view(), name="email-inbound"),
    path("email/events", views.EmailEventsView.as_view(), name="email-events"),
    path("outbox/<str:pk>/retry", views.OutboxRetryView.as_view(), name="outbox-retry"),
]
