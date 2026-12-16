from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.waterpoints.models import Ward


class Advisory(models.Model):
    """An administrator-published shortage notice for a ward."""

    ward = models.ForeignKey(
        Ward, on_delete=models.PROTECT, related_name="advisories"
    )
    message = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="advisories",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Advisory for {self.ward.name}: {self.message[:50]}"

    def _validate_creator_is_administrator(self):
        if self.created_by_id and not self.created_by.is_administrator:
            raise ValidationError(
                {"created_by": "Advisories must be created by an administrator."}
            )

    def clean(self):
        super().clean()
        self._validate_creator_is_administrator()

    def save(self, *args, **kwargs):
        self._validate_creator_is_administrator()
        super().save(*args, **kwargs)
