from django.db import models


class Ward(models.Model):
    """An administrative ward that water points belong to."""

    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
