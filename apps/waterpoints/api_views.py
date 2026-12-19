from rest_framework import generics

from .models import WaterPoint
from .serializers import WaterPointListSerializer


class WaterPointListView(generics.ListAPIView):
    """Public read-only list of active water points for the map."""

    serializer_class = WaterPointListSerializer

    def get_queryset(self):
        return (
            WaterPoint.objects.filter(is_active=True)
            .select_related("ward")
            .order_by("name", "id")
        )
