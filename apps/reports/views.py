from django.shortcuts import render

from apps.waterpoints.models import WaterPoint

from .models import Report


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
