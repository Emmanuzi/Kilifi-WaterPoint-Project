from decimal import Decimal

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.notifications.models import Advisory
from apps.reports.models import Assignment, Report, ReportUpdate
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class AdminRegistrationSmokeTests(TestCase):
    changelist_url_names = (
        "admin:accounts_user_changelist",
        "admin:waterpoints_ward_changelist",
        "admin:waterpoints_waterpoint_changelist",
        "admin:reports_report_changelist",
        "admin:reports_reportupdate_changelist",
        "admin:reports_assignment_changelist",
        "admin:notifications_advisory_changelist",
    )

    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="AdminPass123!",
        )
        cls.technician = User.objects.create_user(
            username="technician",
            password="TechPass123!",
            role=User.Role.TECHNICIAN,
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
        cls.report_update = ReportUpdate.objects.create(
            report=cls.report,
            from_status="",
            to_status=Report.Status.REPORTED,
        )
        cls.assignment = Assignment.objects.create(
            report=cls.report,
            technician=cls.technician,
            assigned_by=cls.superuser,
        )
        cls.advisory = Advisory.objects.create(
            ward=cls.ward,
            message="Planned maintenance in Misufini.",
            created_by=cls.superuser,
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_domain_models_are_registered_in_admin(self):
        for model in (
            User,
            Ward,
            WaterPoint,
            Report,
            ReportUpdate,
            Assignment,
            Advisory,
        ):
            with self.subTest(model=model.__name__):
                self.assertIn(model, admin.site._registry)

    def test_superuser_can_open_every_registered_changelist(self):
        for url_name in self.changelist_url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_workflow_fields_are_read_only_in_admin(self):
        request = RequestFactory().get("/")
        request.user = self.superuser

        water_point_admin = admin.site._registry[WaterPoint]
        report_admin = admin.site._registry[Report]

        readonly_water_point_fields = water_point_admin.get_readonly_fields(
            request, self.water_point
        )
        self.assertIn("status", readonly_water_point_fields)
        self.assertNotIn("is_active", readonly_water_point_fields)

        readonly_report_fields = report_admin.get_readonly_fields(
            request, self.report
        )
        for field_name in ("reference", "status", "rejection_reason"):
            self.assertIn(field_name, readonly_report_fields)
        self.assertFalse(report_admin.has_add_permission(request))
        self.assertFalse(report_admin.has_delete_permission(request))

    def test_status_history_and_assignments_are_read_only_in_admin(self):
        request = RequestFactory().get("/")
        request.user = self.superuser

        for model, obj in (
            (ReportUpdate, self.report_update),
            (Assignment, self.assignment),
        ):
            app_label = model._meta.app_label
            model_name = model._meta.model_name
            model_admin = admin.site._registry[model]

            with self.subTest(model=model.__name__):
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(
                    model_admin.has_change_permission(request, obj)
                )
                self.assertFalse(
                    model_admin.has_delete_permission(request, obj)
                )
                self.assertNotIn(
                    "delete_selected", model_admin.get_actions(request)
                )

                changelist_response = self.client.get(
                    reverse(f"admin:{app_label}_{model_name}_changelist")
                )
                self.assertEqual(changelist_response.status_code, 200)
                self.assertNotContains(
                    changelist_response,
                    reverse(f"admin:{app_label}_{model_name}_add"),
                )

                add_response = self.client.get(
                    reverse(f"admin:{app_label}_{model_name}_add")
                )
                self.assertEqual(add_response.status_code, 403)

                change_response = self.client.post(
                    reverse(
                        f"admin:{app_label}_{model_name}_change",
                        args=[obj.pk],
                    ),
                    {},
                )
                self.assertEqual(change_response.status_code, 403)

                delete_response = self.client.get(
                    reverse(
                        f"admin:{app_label}_{model_name}_delete",
                        args=[obj.pk],
                    )
                )
                self.assertEqual(delete_response.status_code, 403)

    def test_water_point_is_active_can_be_toggled_without_editing_status(self):
        change_url = reverse(
            "admin:waterpoints_waterpoint_change",
            args=[self.water_point.pk],
        )
        base_data = {
            "name": self.water_point.name,
            "ward": self.ward.pk,
            "latitude": str(self.water_point.latitude),
            "longitude": str(self.water_point.longitude),
            "status": WaterPoint.Status.FAULTY,
        }

        response = self.client.post(change_url, base_data)
        self.assertEqual(response.status_code, 302)
        self.water_point.refresh_from_db()
        self.assertFalse(self.water_point.is_active)
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

        response = self.client.post(
            change_url, {**base_data, "is_active": "on"}
        )
        self.assertEqual(response.status_code, 302)
        self.water_point.refresh_from_db()
        self.assertTrue(self.water_point.is_active)
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

    def test_report_workflow_fields_cannot_be_changed_through_admin(self):
        change_url = reverse(
            "admin:reports_report_change",
            args=[self.report.pk],
        )
        response = self.client.post(
            change_url,
            {
                "water_point": self.water_point.pk,
                "category": Report.Category.NO_WATER,
                "description": "Updated description from admin.",
                "reporter_phone": "+254712345678",
                "reference": "KWP-HACKED01",
                "status": Report.Status.VERIFIED,
                "rejection_reason": "Injected rejection reason",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.report.refresh_from_db()
        self.assertEqual(
            self.report.description, "Updated description from admin."
        )
        self.assertEqual(self.report.reference, "KWP-ABCDEFGH")
        self.assertEqual(self.report.status, Report.Status.REPORTED)
        self.assertEqual(self.report.rejection_reason, "")

    def test_advisory_can_be_created_edited_and_deactivated_in_admin(self):
        message = "Water interruption in Misufini on Saturday."
        response = self.client.post(
            reverse("admin:notifications_advisory_add"),
            {
                "ward": self.ward.pk,
                "message": message,
                "created_by": self.superuser.pk,
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        advisory = Advisory.objects.get(message=message)
        self.assertTrue(advisory.is_active)

        response = self.client.post(
            reverse(
                "admin:notifications_advisory_change",
                args=[advisory.pk],
            ),
            {
                "ward": self.ward.pk,
                "message": "Updated Misufini advisory.",
                "created_by": self.superuser.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        advisory.refresh_from_db()
        self.assertEqual(advisory.message, "Updated Misufini advisory.")
        self.assertFalse(advisory.is_active)

    def test_non_staff_users_cannot_access_admin_changelists(self):
        self.client.logout()
        for url_name in self.changelist_url_names:
            with self.subTest(user="anonymous", url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])

        self.client.force_login(self.technician)
        for url_name in self.changelist_url_names:
            with self.subTest(user="technician", url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login/", response["Location"])
