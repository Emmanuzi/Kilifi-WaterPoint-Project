from django.db import models

from apps.accounts.models import KENYAN_PHONE_VALIDATOR
from apps.waterpoints.models import WaterPoint


class Report(models.Model):
    """A resident's fault report for a water point."""

    class Category(models.TextChoices):
        NO_WATER = "no_water", "No water"
        BROKEN_PUMP = "broken_pump", "Broken pump"
        CONTAMINATED = "contaminated", "Contaminated"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        VERIFIED = "verified", "Verified"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"
        REJECTED = "rejected", "Rejected"

    reference = models.CharField(max_length=12, unique=True, editable=False)
    water_point = models.ForeignKey(
        WaterPoint, on_delete=models.PROTECT, related_name="reports"
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    description = models.TextField()
    photo = models.ImageField(
        upload_to="report_photos/%Y/%m/",
        max_length=255,
        blank=True,
    )
    reporter_phone = models.CharField(
        max_length=20,
        validators=[KENYAN_PHONE_VALIDATOR],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.REPORTED,
    )
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"], name="report_status_idx"),
            models.Index(fields=["created_at"], name="report_created_at_idx"),
            models.Index(
                fields=["reporter_phone"], name="report_reporter_phone_idx"
            ),
        ]

    def __str__(self):
        return self.reference
