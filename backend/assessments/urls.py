from django.urls import path

from . import views

urlpatterns = [
    path("assignment-templates", views.TemplateListView.as_view(), name="assignment-templates"),
    path("jobs/<uuid:pk>/assignment", views.JobAssignmentView.as_view(), name="job-assignment"),
    path(
        "applications/<uuid:pk>/assignment/send",
        views.SendAssignmentView.as_view(),
        name="assignment-send",
    ),
    path("applications/<uuid:pk>/assignment", views.AnalysisView.as_view(), name="assignment-analysis"),
    path(
        "applications/<uuid:pk>/assignment/review",
        views.ReviewView.as_view(),
        name="assignment-review",
    ),
    path("assignment/<str:token>", views.TakeAssignmentView.as_view(), name="assignment-take"),
    path(
        "assignment/<str:token>/<str:action>",
        views.TakeAssignmentView.as_view(),
        name="assignment-take-action",
    ),
]
