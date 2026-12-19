import math

from django.db.models import FloatField
from django.db.models.expressions import RawSQL

from .models import WaterPoint

DEFAULT_NEARBY_LIMIT = 5

_NEARBY_DISTANCE_SQL = """
ST_Distance_Sphere(
    POINT(`waterpoints_waterpoint`.`longitude`, `waterpoints_waterpoint`.`latitude`),
    POINT(%s, %s)
)
"""


def get_nearby_water_points(
    latitude,
    longitude,
    limit=DEFAULT_NEARBY_LIMIT,
):
    """Return the nearest active water points ordered by distance in metres."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError) as exc:
        raise ValueError("latitude and longitude must be numbers") from exc

    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("latitude must be between -90 and 90")
    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180")

    distance = RawSQL(
        _NEARBY_DISTANCE_SQL,
        (longitude, latitude),
        output_field=FloatField(),
    )

    return (
        WaterPoint.objects.filter(is_active=True)
        .select_related("ward")
        .annotate(distance_m=distance)
        .order_by("distance_m", "id")[:limit]
    )
