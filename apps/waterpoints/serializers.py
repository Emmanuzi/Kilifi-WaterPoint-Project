from rest_framework import serializers

from .models import WaterPoint


class WaterPointListSerializer(serializers.ModelSerializer):
    """Public map representation of an active water point."""

    ward = serializers.CharField(source="ward.name", read_only=True)
    latitude = serializers.FloatField(read_only=True)
    longitude = serializers.FloatField(read_only=True)

    class Meta:
        model = WaterPoint
        fields = ("id", "name", "ward", "latitude", "longitude", "status")
        read_only_fields = fields
