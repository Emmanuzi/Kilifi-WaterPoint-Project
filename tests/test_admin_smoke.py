from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.notifications.models import Advisory
from apps.reports.models import Report
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class AdminRegistrationSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="AdminPass123!",
        )
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
        )
        cls.report = Report.objects.create(
            reference="KWP-ABCDEFGH",
            water_point=cls.water_point,
            category=Report.Category.NO_WATER,
            description="No water for two days.",
            reporter_phone="+254712345678",
        )
        cls.advisory = Advisory.objects.create(
            ward=cls.ward,
            message="Planned maintenance in Misufini.",
            created_by=cls.superuser,
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_superuser_can_open_every_registered_changelist(self):
        for url_name in (
            "admin:waterpoints_ward_changelist",
            "admin:waterpoints_waterpoint_changelist",
            "admin:reports_report_changelist",
            "admin:notifications_advisory_changelist",
        ):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_workflow_fields_are_read_only_in_admin(self):
        request = RequestFactory().get("/")
        request.user = self.superuser

        water_point_admin = admin.site._registry[WaterPoint]
        report_admin = admin.site._registry[Report]

        self.assertIn(
            "status",
            water_point_admin.get_readonly_fields(request, self.water_point),
        )
        readonly_report_fields = report_admin.get_readonly_fields(
            request, self.report
        )
        for field_name in ("reference", "status", "rejection_reason"):
            self.assertIn(field_name, readonly_report_fields)
        self.assertFalse(report_admin.has_add_permission(request))
        self.assertFalse(report_admin.has_delete_permission(request))

    def test_non_staff_users_cannot_access_admin_changelists(self):
        self.client.logout()
        response = self.client.get(
            reverse("admin:waterpoints_waterpoint_changelist")
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

        technician = User.objects.create_user(
            username="technician",
            password="TechPass123!",
        )
        self.client.force_login(technician)
        response = self.client.get(
            reverse("admin:waterpoints_waterpoint_changelist")
        )
        self.assertEqual(response.status_code, 302)
