from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .serializers import (
    ReportCreateSerializer,
    ReportCreatedSerializer,
    ReportTrackedSerializer,
    ReportTrackSerializer,
)
from .services import TRACKING_ERROR, get_report_for_tracking


class ReportCreateView(APIView):
    """Public endpoint for residents to submit a fault report."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = serializer.save()
        return Response(
            ReportCreatedSerializer(report).data,
            status=status.HTTP_201_CREATED,
        )


class ReportTrackView(APIView):
    """Public endpoint for checking a report with reference and phone."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "report_tracking"

    def post(self, request):
        serializer = ReportTrackSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": TRACKING_ERROR},
                status=status.HTTP_400_BAD_REQUEST,
            )

        report = get_report_for_tracking(
            reference=serializer.validated_data.get("reference", ""),
            reporter_phone=serializer.validated_data.get("reporter_phone", ""),
        )
        if report is None:
            return Response(
                {"detail": TRACKING_ERROR},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(ReportTrackedSerializer(report).data)
