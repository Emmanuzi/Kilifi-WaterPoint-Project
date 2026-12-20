from django.http import Http404
from django.shortcuts import render

from apps.waterpoints.models import WaterPoint

from .models import Report
from .services import REPORT_REFERENCE_RE


def report_create(request):
    """Render the public fault report form for active water points."""
    active_water_points = list(
        WaterPoint.objects.filter(is_active=True).order_by("name")
    )
    active_water_point_ids = {water_point.pk for water_point in active_water_points}

    selected_water_point_id = None
    try:
        requested_id = int(request.GET.get("water_point", ""))
    except (TypeError, ValueError):
        requested_id = None
    if requested_id in active_water_point_ids:
        selected_water_point_id = requested_id

    return render(
        request,
        "reports/report_form.html",
        {
            "active_water_points": active_water_points,
            "selected_water_point_id": selected_water_point_id,
            "categories": Report.Category.choices,
        },
    )


def report_confirmation(request, reference):
    """Show a public confirmation page for a well-formed report reference."""
    if REPORT_REFERENCE_RE.fullmatch(reference) is None:
        raise Http404("Report not found.")

    return render(
        request,
        "reports/report_confirmation.html",
        {"reference": reference},
    )


def report_track(request):
    """Render the public report tracking form."""
    prefilled_reference = ""
    raw_reference = request.GET.get("reference", "")
    if isinstance(raw_reference, str):
        candidate = raw_reference.strip().upper()
        if REPORT_REFERENCE_RE.fullmatch(candidate) is not None:
            prefilled_reference = candidate

    return render(
        request,
        "reports/report_track.html",
        {"prefilled_reference": prefilled_reference},
    )
