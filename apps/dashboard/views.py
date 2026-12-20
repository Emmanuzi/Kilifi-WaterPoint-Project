from django.core.paginator import Paginator
from django.shortcuts import render

from apps.accounts.permissions import administrator_required
from apps.reports.models import Report

REPORTS_PER_PAGE = 20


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
