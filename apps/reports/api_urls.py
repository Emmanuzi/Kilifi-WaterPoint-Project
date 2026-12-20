from django.urls import path

from . import api_views

urlpatterns = [
    path(
        "reports/",
        api_views.ReportCreateView.as_view(),
        name="api-report-create",
    ),
    path(
        "reports/track/",
        api_views.ReportTrackView.as_view(),
        name="api-report-track",
    ),
]
