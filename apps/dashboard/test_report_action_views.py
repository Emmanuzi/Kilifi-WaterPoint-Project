from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Report, ReportUpdate
from apps.reports.services import REJECTION_REASON_ERROR, TRANSITION_ERROR
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class ReportActionTests(TestCase):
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
            username="action-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="action-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="action-superuser",
            email="action-superuser@example.com",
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
            "status": Report.Status.REPORTED,
        }
        data.update(overrides)
        return Report.objects.create(**data)

    def detail_url(self, report):
        return reverse("admin-report-detail", args=[report.reference])

    def verify_url(self, report):
        return reverse("admin-report-verify", args=[report.reference])

    def reject_url(self, report):
        return reverse("admin-report-reject", args=[report.reference])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_action_url_names(self):
        report = self.create_report(1)

        self.assertEqual(
            self.verify_url(report),
            f"/dashboard/reports/{report.reference}/verify/",
        )
        self.assertEqual(
            self.reject_url(report),
            f"/dashboard/reports/{report.reference}/reject/",
        )

    def test_anonymous_requests_redirect_to_login_with_next(self):
        report = self.create_report(1)
        cases = (
            ("verify", self.verify_url(report), {}),
            ("reject", self.reject_url(report), {"reason": "Duplicate"}),
        )

        for action, path, data in cases:
            with self.subTest(action=action):
                response = self.client.post(path, data)

                self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden_for_both_actions(self):
        report = self.create_report(1)
        self.client.force_login(self.technician)

        verify_response = self.client.post(self.verify_url(report))
        reject_response = self.client.post(
            self.reject_url(report),
            {"reason": "Duplicate"},
        )

        self.assertEqual(verify_response.status_code, 403)
        self.assertEqual(reject_response.status_code, 403)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_get_requests_return_405_for_administrator(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        self.assertEqual(
            self.client.get(self.verify_url(report)).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(self.reject_url(report)).status_code,
            405,
        )

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.admin)
        verify_path = reverse("admin-report-verify", args=["KWP-ZZZZZZZZ"])
        reject_path = reverse("admin-report-reject", args=["KWP-ZZZZZZZZ"])

        self.assertEqual(self.client.post(verify_path).status_code, 404)
        self.assertEqual(
            self.client.post(reject_path, {"reason": "Duplicate"}).status_code,
            404,
        )

    def test_administrator_can_verify_reported_report(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.post(self.verify_url(report), follow=True)

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.REPORTED)
        self.assertEqual(update.to_status, Report.Status.VERIFIED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "")
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)
        self.assertContains(response, f"Report {report.reference} verified.")
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Reported &rarr; Verified")
        self.assertNotContains(response, self.verify_url(report))
        self.assertNotContains(response, self.reject_url(report))

    def test_superuser_can_verify_and_reject_reports(self):
        verify_report = self.create_report(1)
        reject_report = self.create_report(2)
        self.client.force_login(self.superuser)

        verify_response = self.client.post(
            self.verify_url(verify_report),
            follow=True,
        )
        reject_response = self.client.post(
            self.reject_url(reject_report),
            {"reason": "Duplicate report"},
            follow=True,
        )

        self.assertRedirects(verify_response, self.detail_url(verify_report))
        self.assertRedirects(reject_response, self.detail_url(reject_report))
        verify_report.refresh_from_db()
        reject_report.refresh_from_db()
        self.assertEqual(verify_report.status, Report.Status.VERIFIED)
        self.assertEqual(reject_report.status, Report.Status.REJECTED)
        self.assertEqual(
            ReportUpdate.objects.get(report=verify_report).changed_by,
            self.superuser,
        )
        self.assertEqual(
            ReportUpdate.objects.get(report=reject_report).changed_by,
            self.superuser,
        )

    def test_verify_on_non_reported_report_rerenders_with_error(self):
        report = self.create_report(1, status=Report.Status.VERIFIED)
        self.client.force_login(self.admin)

        response = self.client.post(self.verify_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/report_detail.html")
        self.assertContains(response, TRANSITION_ERROR)
        self.assertContains(response, "site-message--error")
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_reject_requires_non_blank_reason(self):
        cases = (
            (1, ""),
            (2, "   "),
        )

        for index, reason in cases:
            with self.subTest(reason=reason):
                report = self.create_report(index)
                self.client.force_login(self.admin)

                response = self.client.post(
                    self.reject_url(report),
                    {"reason": reason},
                )

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/report_detail.html",
                )
                self.assertContains(response, REJECTION_REASON_ERROR)
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.REPORTED)
                self.assertEqual(report.rejection_reason, "")
                self.assertEqual(
                    ReportUpdate.objects.filter(report=report).count(),
                    0,
                )
                self.water_point.refresh_from_db()
                self.assertEqual(
                    self.water_point.status,
                    WaterPoint.Status.WORKING,
                )

    def test_administrator_can_reject_report_with_reason(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.post(
            self.reject_url(report),
            {"reason": "  Duplicate of another report.  "},
            follow=True,
        )

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REJECTED)
        self.assertEqual(
            report.rejection_reason,
            "Duplicate of another report.",
        )
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.REPORTED)
        self.assertEqual(update.to_status, Report.Status.REJECTED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "Duplicate of another report.")
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertContains(response, f"Report {report.reference} rejected.")
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Rejection reason")
        self.assertContains(response, "Duplicate of another report.")
        self.assertContains(response, "Reported &rarr; Rejected")
        self.assertNotContains(response, self.verify_url(report))
        self.assertNotContains(response, self.reject_url(report))

    def test_reject_service_error_rerenders_detail_and_preserves_input(self):
        report = self.create_report(1, status=Report.Status.VERIFIED)
        self.client.force_login(self.admin)

        response = self.client.post(
            self.reject_url(report),
            {"reason": "Duplicate of another report."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/report_detail.html")
        self.assertContains(response, TRANSITION_ERROR)
        self.assertContains(response, "site-message--error")
        self.assertEqual(
            response.context["reject_form"]["reason"].value(),
            "Duplicate of another report.",
        )
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(report.rejection_reason, "")
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_blank_reject_on_processed_report_still_shows_error(self):
        report = self.create_report(1, status=Report.Status.REJECTED)
        self.client.force_login(self.admin)

        response = self.client.post(self.reject_url(report), {"reason": ""})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, REJECTION_REASON_ERROR)
        self.assertContains(response, "site-message--error")

    def test_rejecting_reported_report_keeps_other_qualifying_fault(self):
        resolved_report = self.create_report(
            1,
            status=Report.Status.RESOLVED,
        )
        report = self.create_report(2)
        self.water_point.status = WaterPoint.Status.FAULTY
        self.water_point.save(update_fields=["status"])
        self.client.force_login(self.admin)

        response = self.client.post(
            self.reject_url(report),
            {"reason": "Duplicate of another report."},
            follow=True,
        )

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        resolved_report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REJECTED)
        self.assertEqual(resolved_report.status, Report.Status.RESOLVED)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_detail_shows_action_controls_only_for_reported_report(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.verify_url(report))
        self.assertContains(response, self.reject_url(report))
        self.assertContains(response, "Verify report")
        self.assertContains(response, "Reject report")
        self.assertContains(response, "csrfmiddlewaretoken", count=3)
        self.assertContains(
            response,
            'class="report-status-badge report-status-badge--reported"',
        )

        other_statuses = (
            Report.Status.VERIFIED,
            Report.Status.ASSIGNED,
            Report.Status.IN_PROGRESS,
            Report.Status.RESOLVED,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )
        for offset, status in enumerate(other_statuses, start=2):
            with self.subTest(status=status):
                other_report = self.create_report(offset, status=status)
                response = self.client.get(self.detail_url(other_report))

                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, self.verify_url(other_report))
                self.assertNotContains(response, self.reject_url(other_report))
                self.assertNotContains(response, "Verify report")
                self.assertNotContains(response, "Reject report")
                self.assertNotContains(response, 'name="reason"')

    def test_action_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".site-messages", css)
        self.assertIn(".site-message--success", css)
        self.assertIn(".site-message--error", css)
        self.assertIn(".button--danger", css)
        self.assertIn(".report-actions__grid", css)
        self.assertIn(".report-action", css)
