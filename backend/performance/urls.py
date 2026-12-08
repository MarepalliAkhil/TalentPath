from django.urls import path

from . import views

urlpatterns = [
    path("performance", views.OverviewView.as_view(), name="performance"),
    path("performance/cycles", views.CycleView.as_view(), name="performance-cycles"),
    path("performance/goals", views.GoalsView.as_view(), name="performance-goals"),
    path("performance/goals/suggest", views.SuggestGoalsView.as_view(), name="performance-goals-suggest"),
    path("performance/goals/<uuid:pk>", views.GoalView.as_view(), name="performance-goal"),
    path("performance/reviews/<uuid:pk>", views.ReviewView.as_view(), name="performance-review"),
    path("performance/reviews/<uuid:pk>/self", views.SelfReviewView.as_view(), name="performance-self"),
    path(
        "performance/reviews/<uuid:pk>/manager", views.ManagerReviewView.as_view(), name="performance-manager"
    ),
    path(
        "performance/reviews/<uuid:pk>/draft-comment",
        views.DraftCommentView.as_view(),
        name="performance-draft",
    ),
    path("performance/reviews/<uuid:pk>/hr-decision", views.HrDecisionView.as_view(), name="performance-hr"),
    path("insights/reports", views.ReportsView.as_view(), name="insights-reports"),
    path("insights/workload", views.TeamWorkloadView.as_view(), name="insights-workload"),
    path("insights/pending", views.PendingView.as_view(), name="insights-pending"),
    path("me/workload", views.MyWorkloadView.as_view(), name="my-workload"),
]
