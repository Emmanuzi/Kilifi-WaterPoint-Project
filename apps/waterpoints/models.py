from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .validators import validate_photo


class Ward(models.Model):
    """An administrative ward that water points belong to."""

    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class WaterPoint(models.Model):
    """A registered community water point in the pilot ward."""

    class Status(models.TextChoices):
        WORKING = "working", "Working"
        FAULTY = "faulty", "Faulty"

    name = models.CharField(max_length=150)
    ward = models.ForeignKey(
        Ward, on_delete=models.PROTECT, related_name="water_points"
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
        help_text="Latitude in decimal degrees (Y coordinate).",
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
        help_text="Longitude in decimal degrees (X coordinate).",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.WORKING,
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Controls public listing and acceptance of new reports.",
    )
    photo = models.ImageField(
        upload_to="water_point_photos/%Y/%m/",
        max_length=255,
        blank=True,
        validators=[validate_photo],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(
                fields=["ward", "status"], name="waterpoint_ward_status_idx"
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(latitude__gte=-90, latitude__lte=90),
                name="waterpoint_latitude_range",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__gte=-180, longitude__lte=180),
                name="waterpoint_longitude_range",
            ),
        ]

    def __str__(self):
        return self.name
