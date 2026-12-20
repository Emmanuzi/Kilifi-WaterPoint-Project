from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Report, ReportUpdate
from apps.reports.services import TRANSITION_ERROR
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class ReportCloseViewTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            status=WaterPoint.Status.WORKING,
            is_active=True,
        )
        cls.admin = User.objects.create_user(
            username="close-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="close-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="close-superuser",
            email="close-superuser@example.com",
            password=cls.password,
        )

    def make_reference(self, index):
        return f"KWP-{index:08d}"

    def create_report(self, index, **overrides):
        data = {
            "reference": self.make_reference(index),
            "water_point": self.water_point,
            "category": Report.Category.NO_WATER,
            "description": "Reported fault description",
            "reporter_phone": "+254712345678",
            "status": Report.Status.RESOLVED,
        }
        data.update(overrides)
        return Report.objects.create(**data)

    def detail_url(self, report):
        return reverse("admin-report-detail", args=[report.reference])

    def close_url(self, report):
        return reverse("admin-report-close", args=[report.reference])

    def mark_water_point_faulty(self):
        self.water_point.status = WaterPoint.Status.FAULTY
        self.water_point.save(update_fields=["status"])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_close_url_name(self):
        report = self.create_report(1)

        self.assertEqual(
            self.close_url(report),
            f"/dashboard/reports/{report.reference}/close/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        report = self.create_report(1)
        path = self.close_url(report)

        response = self.client.post(path)

        self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden(self):
        report = self.create_report(1)
        self.client.force_login(self.technician)

        response = self.client.post(self.close_url(report))

        self.assertEqual(response.status_code, 403)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_get_request_returns_405_for_administrator(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.close_url(report))

        self.assertEqual(response.status_code, 405)

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.admin)
        path = reverse("admin-report-close", args=["KWP-ZZZZZZZZ"])

        response = self.client.post(path)

        self.assertEqual(response.status_code, 404)

    def test_administrator_can_close_resolved_report_and_reconcile_point(self):
        self.mark_water_point_faulty()
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.post(self.close_url(report), follow=True)

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.CLOSED)
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.RESOLVED)
        self.assertEqual(update.to_status, Report.Status.CLOSED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "")
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertContains(response, f"Report {report.reference} closed.")
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Resolved &rarr; Closed")
        self.assertNotContains(response, self.close_url(report))
        self.assertNotContains(response, "Close report")

    def test_superuser_can_close_resolved_report(self):
        report = self.create_report(1)
        self.client.force_login(self.superuser)

        response = self.client.post(self.close_url(report), follow=True)

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.CLOSED)
        self.assertEqual(
            ReportUpdate.objects.get(report=report).changed_by,
            self.superuser,
        )

    def test_closing_keeps_fault_when_another_qualifying_report_remains(self):
        self.mark_water_point_faulty()
        report = self.create_report(1)
        other_report = self.create_report(
            2,
            status=Report.Status.VERIFIED,
        )
        self.client.force_login(self.admin)

        response = self.client.post(self.close_url(report), follow=True)

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        other_report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.CLOSED)
        self.assertEqual(other_report.status, Report.Status.VERIFIED)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_closing_last_qualifying_report_ignores_non_qualifying_reports(
        self,
    ):
        self.mark_water_point_faulty()
        report = self.create_report(1)
        self.create_report(2, status=Report.Status.REPORTED)
        self.create_report(3, status=Report.Status.REJECTED)
        self.client.force_login(self.admin)

        response = self.client.post(self.close_url(report), follow=True)

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.CLOSED)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

    def test_invalid_statuses_are_rejected_without_changes(self):
        statuses = (
            Report.Status.REPORTED,
            Report.Status.VERIFIED,
            Report.Status.ASSIGNED,
            Report.Status.IN_PROGRESS,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )

        for index, status in enumerate(statuses, start=1):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.water_point.refresh_from_db()
                water_point_status = self.water_point.status
                self.client.force_login(self.admin)

                response = self.client.post(self.close_url(report))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/report_detail.html",
                )
                self.assertContains(response, TRANSITION_ERROR)
                self.assertContains(response, "site-message--error")
                report.refresh_from_db()
                self.water_point.refresh_from_db()
                self.assertEqual(report.status, status)
                self.assertEqual(
                    ReportUpdate.objects.filter(report=report).count(),
                    0,
                )
                self.assertEqual(
                    self.water_point.status,
                    water_point_status,
                )

    def test_detail_shows_close_control_only_for_resolved_reports(self):
        resolved_report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(resolved_report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.close_url(resolved_report))
        self.assertContains(response, "Close report")
        self.assertContains(response, "csrfmiddlewaretoken", count=2)

        other_statuses = (
            Report.Status.REPORTED,
            Report.Status.VERIFIED,
            Report.Status.ASSIGNED,
            Report.Status.IN_PROGRESS,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )
        for index, status in enumerate(other_statuses, start=2):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, self.close_url(report))
                self.assertNotContains(response, "Close report")
