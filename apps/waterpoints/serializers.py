import math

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


class NearbyQuerySerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)

    def validate_latitude(self, value):
        if not math.isfinite(value):
            raise serializers.ValidationError("Enter a finite number.")
        return value

    def validate_longitude(self, value):
        if not math.isfinite(value):
            raise serializers.ValidationError("Enter a finite number.")
        return value


class NearbyWaterPointSerializer(WaterPointListSerializer):
    """Active water point with its distance from the requested coordinate."""

    distance_m = serializers.FloatField(read_only=True)

    class Meta(WaterPointListSerializer.Meta):
        fields = WaterPointListSerializer.Meta.fields + ("distance_m",)
        read_only_fields = fields
