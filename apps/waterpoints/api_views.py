from rest_framework import generics

from .models import WaterPoint
from .serializers import (
    NearbyQuerySerializer,
    NearbyWaterPointSerializer,
    WaterPointListSerializer,
)
from .services import get_nearby_water_points


class WaterPointListView(generics.ListAPIView):
    """Public read-only list of active water points for the map."""

    serializer_class = WaterPointListSerializer

    def get_queryset(self):
        return (
            WaterPoint.objects.filter(is_active=True)
            .select_related("ward")
            .order_by("name", "id")
        )


class NearbyWaterPointListView(generics.ListAPIView):
    """Public list of nearest active water points to a coordinate."""

    serializer_class = NearbyWaterPointSerializer

    def get_queryset(self):
        query = NearbyQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return get_nearby_water_points(
            latitude=query.validated_data["latitude"],
            longitude=query.validated_data["longitude"],
        )
