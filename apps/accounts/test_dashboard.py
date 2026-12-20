from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .context_processors import role_dashboard
from .dashboard import (
    ADMINISTRATOR_DASHBOARD_URL_NAME,
    TECHNICIAN_DASHBOARD_URL_NAME,
    get_dashboard_url,
    get_dashboard_url_name,
)

User = get_user_model()


class DashboardDestinationTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="dashboard-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="dashboard-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="dashboard-superuser",
            email="dashboard-superuser@example.com",
            password=cls.password,
        )

    def test_administrator_destination_is_report_queue(self):
        self.assertEqual(
            get_dashboard_url_name(self.admin),
            ADMINISTRATOR_DASHBOARD_URL_NAME,
        )
        self.assertEqual(
            get_dashboard_url(self.admin),
            reverse("admin-report-queue"),
        )
        self.assertEqual(get_dashboard_url(self.admin), "/dashboard/reports/")

    def test_technician_destination_is_my_jobs(self):
        self.assertEqual(
            get_dashboard_url_name(self.technician),
            TECHNICIAN_DASHBOARD_URL_NAME,
        )
        self.assertEqual(
            get_dashboard_url(self.technician),
            reverse("technician-jobs"),
        )
        self.assertEqual(get_dashboard_url(self.technician), "/dashboard/jobs/")

    def test_superuser_destination_is_report_queue(self):
        self.assertEqual(
            get_dashboard_url_name(self.superuser),
            ADMINISTRATOR_DASHBOARD_URL_NAME,
        )
        self.assertEqual(
            get_dashboard_url(self.superuser),
            reverse("admin-report-queue"),
        )

    def test_anonymous_user_has_no_dashboard_destination(self):
        anonymous = AnonymousUser()

        self.assertIsNone(get_dashboard_url_name(anonymous))
        self.assertIsNone(get_dashboard_url(anonymous))

    def test_context_processor_exposes_matching_role_dashboard_url(self):
        request = RequestFactory().get("/")

        for user, expected_url in (
            (self.admin, reverse("admin-report-queue")),
            (self.technician, reverse("technician-jobs")),
            (self.superuser, reverse("admin-report-queue")),
            (AnonymousUser(), None),
        ):
            with self.subTest(username=getattr(user, "username", "anonymous")):
                request.user = user

                self.assertEqual(
                    role_dashboard(request),
                    {"dashboard_url": expected_url},
                )
