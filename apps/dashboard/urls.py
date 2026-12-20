from django.urls import path

from . import views

urlpatterns = [
    path("reports/", views.report_queue, name="admin-report-queue"),
    path("jobs/", views.my_jobs, name="technician-jobs"),
]
