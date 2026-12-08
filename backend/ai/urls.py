from django.urls import path

from . import views
from . import views_hiring as hv

urlpatterns = [
    path("ai/status", views.StatusView.as_view(), name="ai-status"),
    path("ai/chat", views.ChatView.as_view(), name="ai-chat"),
    path("ai/consent", views.ConsentView.as_view(), name="ai-consent"),
    path("ai/memory", views.MemoryView.as_view(), name="ai-memory"),
    path("ai/proposals", views.ProposalListView.as_view(), name="ai-proposals"),
    path("ai/proposals/<uuid:pk>/confirm", views.ProposalConfirmView.as_view(), name="ai-proposal-confirm"),
    path("ai/proposals/<uuid:pk>/cancel", views.ProposalCancelView.as_view(), name="ai-proposal-cancel"),
    path("ai/settings", views.SettingsView.as_view(), name="ai-settings"),
    path("ai/usage", views.UsageView.as_view(), name="ai-usage"),
    # Prompt 9: career coach (candidates)
    path("ai/coach/jobs", hv.CoachJobsView.as_view(), name="ai-coach-jobs"),
    path("ai/coach/resume-feedback", hv.ResumeFeedbackView.as_view(), name="ai-coach-resume"),
    path("ai/coach/interview-prep", hv.InterviewPrepView.as_view(), name="ai-coach-prep"),
    path("ai/coach/practice", hv.PracticeListView.as_view(), name="ai-coach-practice"),
    path("ai/coach/practice/<uuid:pk>", hv.PracticeDetailView.as_view(), name="ai-coach-practice-detail"),
    path(
        "ai/coach/practice/<uuid:pk>/answer", hv.PracticeAnswerView.as_view(), name="ai-coach-practice-answer"
    ),
    # Prompt 9: recruiter copilot
    path("ai/copilot/job-description", hv.JobDescriptionDraftView.as_view(), name="ai-copilot-jd"),
    path("ai/copilot/bias-check", hv.BiasCheckView.as_view(), name="ai-copilot-bias"),
    path(
        "ai/copilot/applications/<uuid:pk>/summary",
        hv.CandidateSummaryView.as_view(),
        name="ai-copilot-summary",
    ),
    path(
        "ai/copilot/applications/<uuid:pk>/message-draft",
        hv.MessageDraftView.as_view(),
        name="ai-copilot-draft",
    ),
    path(
        "ai/copilot/applications/<uuid:pk>/message", hv.MessageSendView.as_view(), name="ai-copilot-message"
    ),
    path("ai/copilot/rounds/<uuid:pk>/kit-draft", hv.KitDraftView.as_view(), name="ai-copilot-kit-draft"),
    path("ai/copilot/rounds/<uuid:pk>/kit", hv.KitView.as_view(), name="ai-copilot-kit"),
]
