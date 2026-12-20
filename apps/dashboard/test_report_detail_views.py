from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Report, ReportUpdate
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class ReportDetailTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            status=WaterPoint.Status.FAULTY,
            is_active=True,
        )
        cls.inactive_point = WaterPoint.objects.create(
            name="Old Misufini Well",
            ward=cls.ward,
            latitude=Decimal("-3.599200"),
            longitude=Decimal("39.844300"),
            is_active=False,
        )
        cls.admin = User.objects.create_user(
            username="detail-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="detail-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="detail-superuser",
            email="detail-superuser@example.com",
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

    def add_update(
        self,
        report,
        from_status,
        to_status,
        *,
        actor=None,
        note="",
    ):
        return ReportUpdate.objects.create(
            report=report,
            from_status=from_status,
            to_status=to_status,
            changed_by=actor,
            note=note,
        )

    def detail_url(self, report):
        return reverse("admin-report-detail", args=[report.reference])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(
            parse_qs(parsed.query),
            {"next": [original_path]},
        )

    def test_detail_url_name(self):
        self.assertEqual(
            reverse("admin-report-detail", args=["KWP-ABCDEFGH"]),
            "/dashboard/reports/KWP-ABCDEFGH/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        report = self.create_report(1)
        path = self.detail_url(report)

        response = self.client.get(path)

        self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden(self):
        report = self.create_report(1)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 403)

    def test_administrator_and_superuser_can_view_detail(self):
        report = self.create_report(1)

        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/report_detail.html",
                )
                self.assertContains(response, report.reference)
                self.assertContains(
                    response,
                    f"Report {report.reference} | Kilifi WaterPoint",
                )

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("admin-report-detail", args=["KWP-ZZZZZZZZ"])
        )

        self.assertEqual(response.status_code, 404)

    def test_detail_displays_report_water_point_photo_and_history(self):
        report = self.create_report(
            1,
            status=Report.Status.VERIFIED,
            category=Report.Category.BROKEN_PUMP,
            description="Pump handle is broken\nand water is not flowing.",
            reporter_phone="+254799999999",
            photo="report_photos/2026/12/demo.png",
        )
        self.add_update(
            report,
            "",
            Report.Status.REPORTED,
            actor=None,
            note="",
        )
        self.add_update(
            report,
            Report.Status.REPORTED,
            Report.Status.VERIFIED,
            actor=self.admin,
            note="Checked the site",
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, report.reference)
        self.assertContains(
            response,
            'class="report-status-badge report-status-badge--verified"',
        )
        self.assertContains(response, "Broken pump")
        self.assertContains(response, "Pump handle is broken")
        self.assertContains(response, "and water is not flowing.")
        self.assertContains(response, report.reporter_phone)
        self.assertContains(response, self.water_point.name)
        self.assertContains(response, self.water_point.ward.name)
        self.assertContains(response, "Faulty")
        self.assertContains(
            response,
            f"{self.water_point.latitude}, {self.water_point.longitude}",
        )
        self.assertContains(
            response,
            'src="/media/report_photos/2026/12/demo.png"',
        )
        self.assertContains(
            response,
            f'alt="Photo attached to report {report.reference}"',
        )
        self.assertContains(
            response,
            reverse("waterpoint-detail", args=[self.water_point.pk]),
        )
        self.assertContains(response, "New &rarr; Reported")
        self.assertContains(response, "Reported &rarr; Verified")
        self.assertContains(response, "Resident")
        self.assertContains(response, "Amina Juma")
        self.assertContains(response, "Checked the site")

    def test_detail_shows_photo_placeholder_when_no_photo(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertContains(
            response,
            "No photo was attached to this report.",
        )
        self.assertNotContains(response, "<img")

    def test_detail_shows_rejection_reason_when_present(self):
        report = self.create_report(
            1,
            status=Report.Status.REJECTED,
            rejection_reason="Duplicate of another report.",
        )
        self.add_update(
            report,
            "",
            Report.Status.REPORTED,
        )
        self.add_update(
            report,
            Report.Status.REPORTED,
            Report.Status.REJECTED,
            actor=self.admin,
            note="Duplicate of another report.",
        )

        self.client.force_login(self.admin)
        response = self.client.get(self.detail_url(report))

        self.assertContains(response, "Rejection reason")
        self.assertContains(response, "Duplicate of another report.")

    def test_inactive_water_point_report_is_visible_to_staff(self):
        report = self.create_report(
            1,
            water_point=self.inactive_point,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertContains(response, report.reference)
        self.assertContains(response, self.inactive_point.name)
        self.assertContains(
            response,
            "This water point is inactive and hidden from public pages.",
        )
        self.assertNotContains(
            response,
            reverse("waterpoint-detail", args=[self.inactive_point.pk]),
        )

    def test_empty_history_shows_empty_state(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertContains(
            response,
            "No status history is recorded for this report.",
        )

    def test_queue_references_link_to_detail_page(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(reverse("admin-report-queue"))

        self.assertContains(
            response,
            f'<a class="queue-item__reference" href="{self.detail_url(report)}">',
        )

    def test_detail_query_count_does_not_grow_with_history_length(self):
        report = self.create_report(1, status=Report.Status.VERIFIED)
        self.add_update(report, "", Report.Status.REPORTED)
        for index in range(2, 8):
            self.add_update(
                report,
                Report.Status.REPORTED,
                Report.Status.VERIFIED,
                actor=self.admin,
                note=f"History note {index}",
            )
        self.client.force_login(self.admin)

        # Session, authenticated user, report, history, history actors,
        # assignments, active technician choices.
        with self.assertNumQueries(7):
            response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["report"].updates.all()), 7)

    def test_detail_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".report-detail__section", css)
        self.assertIn(".report-detail__facts", css)
        self.assertIn(".report-detail__photo", css)
        self.assertIn(".report-history", css)
        self.assertIn(".report-history__item", css)
