from django.core.paginator import Paginator
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404, render

from apps.accounts.permissions import administrator_required, technician_required
from apps.reports.models import Assignment, Report

REPORTS_PER_PAGE = 20
JOBS_PER_PAGE = 20
CURRENT_JOB_STATUSES = (
    Report.Status.ASSIGNED,
    Report.Status.IN_PROGRESS,
)


@administrator_required
def report_queue(request):
    """Render the administrator report queue with an optional status filter."""
    status_choices = Report.Status.choices
    valid_statuses = {value for value, _ in status_choices}
    raw_status = request.GET.get("status", "")
    status_filter = raw_status if raw_status in valid_statuses else ""

    reports = Report.objects.select_related(
        "water_point",
        "water_point__ward",
    )
    if status_filter:
        reports = reports.filter(status=status_filter)
    reports = reports.order_by("-created_at", "-id")

    page_obj = Paginator(reports, REPORTS_PER_PAGE).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "dashboard/report_queue.html",
        {
            "page_obj": page_obj,
            "status_filter": status_filter,
            "status_choices": status_choices,
        },
    )


@administrator_required
def report_detail(request, reference):
    """Render the administrator detail view for one report."""
    report = get_object_or_404(
        Report.objects.select_related(
            "water_point",
            "water_point__ward",
        ).prefetch_related("updates__changed_by"),
        reference=reference,
    )

    return render(
        request,
        "dashboard/report_detail.html",
        {"report": report},
    )


@technician_required
def my_jobs(request):
    """Render the signed-in technician's current assigned and in-progress jobs."""
    latest_assignment = Assignment.objects.filter(
        report=OuterRef("pk"),
    ).order_by("-assigned_at", "-id")

    jobs = (
        Report.objects.select_related("water_point", "water_point__ward")
        .annotate(
            current_technician_id=Subquery(
                latest_assignment.values("technician_id")[:1]
            ),
            current_assigned_at=Subquery(
                latest_assignment.values("assigned_at")[:1]
            ),
        )
        .filter(
            status__in=CURRENT_JOB_STATUSES,
            current_technician_id=request.user.pk,
        )
        .order_by("-current_assigned_at", "-id")
    )

    page_obj = Paginator(jobs, JOBS_PER_PAGE).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "dashboard/my_jobs.html",
        {"page_obj": page_obj},
    )
