from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.waterpoints.models import WaterPoint
from apps.waterpoints.validators import validate_photo

from .models import Report
from .services import create_report, normalize_kenyan_phone


class ReportCreateSerializer(serializers.ModelSerializer):
    """Validate and create a resident's fault report through the service layer."""

    water_point = serializers.PrimaryKeyRelatedField(
        queryset=WaterPoint.objects.all(),
        error_messages={
            "does_not_exist": "Select an active water point.",
            "incorrect_type": "Select an active water point.",
        },
    )
    reporter_phone = serializers.CharField(max_length=20, write_only=True)
    photo = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Report
        fields = (
            "water_point",
            "category",
            "description",
            "reporter_phone",
            "photo",
        )

    def validate_water_point(self, value):
        if not value.is_active:
            raise serializers.ValidationError("Select an active water point.")
        return value

    def validate_reporter_phone(self, value):
        try:
            return normalize_kenyan_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc

    def validate_photo(self, value):
        if value is None:
            return value
        try:
            validate_photo(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value

    def validate_description(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Enter a description.")
        return value

    def create(self, validated_data):
        try:
            return create_report(**validated_data)
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                detail = exc.message_dict
            else:
                detail = {"non_field_errors": exc.messages}
            raise serializers.ValidationError(detail) from exc


class ReportCreatedSerializer(serializers.ModelSerializer):
    """Safe public response after a report is submitted."""

    water_point = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = (
            "reference",
            "status",
            "category",
            "water_point",
            "created_at",
        )
        read_only_fields = fields

    def get_water_point(self, obj):
        return {"id": obj.water_point_id, "name": obj.water_point.name}
