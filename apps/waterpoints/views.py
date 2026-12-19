from django.shortcuts import get_object_or_404, render

from .models import WaterPoint


def home(request):
    """Render the public home page."""
    return render(request, "home.html")


def map_view(request):
    """Render the public interactive map page."""
    return render(request, "waterpoints/map.html")


def waterpoint_detail(request, pk):
    """Render a public detail page for an active water point."""
    water_point = get_object_or_404(
        WaterPoint.objects.select_related("ward"),
        pk=pk,
        is_active=True,
    )
    return render(
        request,
        "waterpoints/waterpoint_detail.html",
        {"water_point": water_point},
    )
