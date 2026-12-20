from django.urls import path

from . import views

urlpatterns = [
    path("advisories/", views.advisory_list, name="admin-advisory-list"),
    path(
        "advisories/new/",
        views.advisory_create,
        name="admin-advisory-create",
    ),
    path(
        "advisories/<int:pk>/edit/",
        views.advisory_edit,
        name="admin-advisory-edit",
    ),
    path(
        "advisories/<int:pk>/deactivate/",
        views.advisory_deactivate,
        name="admin-advisory-deactivate",
    ),
    path(
        "advisories/<int:pk>/reactivate/",
        views.advisory_reactivate,
        name="admin-advisory-reactivate",
    ),
    path("reports/", views.report_queue, name="admin-report-queue"),
    path(
        "reports/<str:reference>/verify/",
        views.report_verify,
        name="admin-report-verify",
    ),
    path(
        "reports/<str:reference>/reject/",
        views.report_reject,
        name="admin-report-reject",
    ),
    path(
        "reports/<str:reference>/assign/",
        views.report_assign,
        name="admin-report-assign",
    ),
    path(
        "reports/<str:reference>/close/",
        views.report_close,
        name="admin-report-close",
    ),
    path(
        "reports/<str:reference>/",
        views.report_detail,
        name="admin-report-detail",
    ),
    path(
        "jobs/<str:reference>/start/",
        views.job_start,
        name="technician-job-start",
    ),
    path(
        "jobs/<str:reference>/resolve/",
        views.job_resolve,
        name="technician-job-resolve",
    ),
    path(
        "jobs/<str:reference>/",
        views.job_detail,
        name="technician-job-detail",
    ),
    path("jobs/", views.my_jobs, name="technician-jobs"),
]
