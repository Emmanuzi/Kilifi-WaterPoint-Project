from django.urls import path

from . import views

urlpatterns = [
    path("new/", views.report_create, name="report-create"),
    path(
        "submitted/<str:reference>/",
        views.report_confirmation,
        name="report-confirmation",
    ),
    path("track/", views.report_track, name="report-track"),
]
