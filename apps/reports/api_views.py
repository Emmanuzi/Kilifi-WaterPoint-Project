from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import ReportCreateSerializer, ReportCreatedSerializer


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
