import math

from django.core.exceptions import ValidationError
from django.db.models import FloatField
from django.db.models.expressions import RawSQL

from .models import Ward, WaterPoint

DEFAULT_NEARBY_LIMIT = 5
PHOTO_UNCHANGED = object()
WATERPOINT_ACTOR_ERROR = "Only an active administrator can manage water points."
WATERPOINT_NAME_ERROR = "Enter a water point name."
WATERPOINT_WARD_ERROR = "Select a ward for the water point."
WATERPOINT_STATE_ERROR = "Only a saved water point can be changed."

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


def _validate_water_point_actor(actor):
    if (
        actor is None
        or getattr(actor, "pk", None) is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
        or getattr(getattr(actor, "_state", None), "adding", True)
        or not getattr(actor, "is_administrator", False)
    ):
        raise ValidationError(WATERPOINT_ACTOR_ERROR)


def _validate_saved_water_point(water_point):
    if (
        not isinstance(water_point, WaterPoint)
        or water_point.pk is None
        or getattr(water_point._state, "adding", True)
    ):
        raise ValidationError(WATERPOINT_STATE_ERROR)


def _validate_water_point_ward(ward):
    if (
        not isinstance(ward, Ward)
        or ward.pk is None
        or getattr(ward._state, "adding", True)
    ):
        raise ValidationError({"ward": WATERPOINT_WARD_ERROR})


def _clean_water_point_name(name):
    if not isinstance(name, str) or not name.strip():
        raise ValidationError({"name": WATERPOINT_NAME_ERROR})
    return name.strip()


def _empty_photo_value(photo):
    return photo is None or photo is False or photo == ""


def create_water_point(
    *,
    name,
    ward,
    latitude,
    longitude,
    is_active=True,
    photo=None,
    actor,
):
    """Create an active-state-selectable water point with status working."""
    _validate_water_point_actor(actor)
    cleaned_name = _clean_water_point_name(name)
    _validate_water_point_ward(ward)

    water_point = WaterPoint(
        name=cleaned_name,
        ward=ward,
        latitude=latitude,
        longitude=longitude,
        status=WaterPoint.Status.WORKING,
        is_active=is_active,
        photo=None if _empty_photo_value(photo) else photo,
    )
    water_point.full_clean()
    water_point.save()
    return water_point


def update_water_point(
    water_point,
    *,
    name,
    ward,
    latitude,
    longitude,
    is_active,
    photo=PHOTO_UNCHANGED,
    actor,
):
    """Update water point details without changing its derived status."""
    _validate_saved_water_point(water_point)
    _validate_water_point_actor(actor)
    cleaned_name = _clean_water_point_name(name)
    _validate_water_point_ward(ward)

    water_point.name = cleaned_name
    water_point.ward = ward
    water_point.latitude = latitude
    water_point.longitude = longitude
    water_point.is_active = is_active
    update_fields = [
        "name",
        "ward",
        "latitude",
        "longitude",
        "is_active",
        "updated_at",
    ]

    if photo is not PHOTO_UNCHANGED:
        water_point.photo = "" if _empty_photo_value(photo) else photo
        update_fields.append("photo")

    water_point.full_clean(
        exclude=() if photo is not PHOTO_UNCHANGED else ("photo",)
    )
    water_point.save(update_fields=update_fields)
    return water_point


def set_water_point_active(water_point, *, is_active, actor):
    """Set a water point's active state without deleting or altering data."""
    _validate_saved_water_point(water_point)
    _validate_water_point_actor(actor)
    if not isinstance(is_active, bool):
        raise ValidationError("Invalid water point active state.")

    if water_point.is_active != is_active:
        water_point.is_active = is_active
        water_point.save(update_fields=["is_active", "updated_at"])
    return water_point
