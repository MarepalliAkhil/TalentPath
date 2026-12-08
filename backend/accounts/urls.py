from django.urls import path

from . import people_views, views
from .tour import TourView

urlpatterns = [
    path("profile", views.ProfileView.as_view(), name="profile"),
    path("tour", TourView.as_view(), name="tour"),
    path("profile/password", views.PasswordChangeView.as_view(), name="profile-password"),
    path("profile/photo", views.ProfilePhotoView.as_view(), name="profile-photo"),
    path("profile/notifications", views.NotificationPrefsView.as_view(), name="profile-notifications"),
    path("demo/config", views.DemoConfigView.as_view(), name="demo-config"),
    path("users", views.UserListCreateView.as_view(), name="users"),
    path("hiring-managers", views.HiringManagerListView.as_view(), name="hiring-managers"),
    path("users/<uuid:pk>", views.UserDetailView.as_view(), name="user-detail"),
    path("people/<uuid:pk>/exit", people_views.PersonExitView.as_view(), name="person-exit"),
    path("admin/reports", people_views.AdminReportsView.as_view(), name="admin-reports"),
    path("people/<uuid:pk>/hiring-record", people_views.HiringRecordView.as_view(), name="hiring-record"),
    path(
        "people/<uuid:pk>/hiring-record/grants",
        people_views.HiringRecordGrantsView.as_view(),
        name="hiring-record-grants",
    ),
    path(
        "people/<uuid:pk>/hiring-record/grants/<uuid:grant>",
        people_views.HiringRecordGrantDetailView.as_view(),
        name="hiring-record-grant",
    ),
]
