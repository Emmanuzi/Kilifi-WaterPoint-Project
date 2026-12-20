from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Assignment, Report
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class JobDetailTests(TestCase):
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
            status=WaterPoint.Status.WORKING,
            is_active=False,
        )
        cls.admin = User.objects.create_user(
            username="job-detail-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="job-detail-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            first_name="Juma",
            last_name="Ali",
        )
        cls.other_technician = User.objects.create_user(
            username="job-detail-other",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="job-detail-superuser",
            email="job-detail-superuser@example.com",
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
            "status": Report.Status.ASSIGNED,
        }
        data.update(overrides)
        return Report.objects.create(**data)

    def assign(self, report, technician=None, *, assigned_by=None):
        return Assignment.objects.create(
            report=report,
            technician=technician or self.technician,
            assigned_by=assigned_by or self.admin,
        )

    def detail_url(self, report):
        return reverse("technician-job-detail", args=[report.reference])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_job_detail_url_name(self):
        report = self.create_report(1)

        self.assertEqual(
            self.detail_url(report),
            f"/dashboard/jobs/{report.reference}/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        report = self.create_report(1)
        path = self.detail_url(report)

        response = self.client.get(path)

        self.assert_redirects_to_login(response, path)

    def test_administrator_and_superuser_are_forbidden(self):
        report = self.create_report(1)
        self.assign(report)

        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 403)

    def test_technician_can_view_assigned_and_in_progress_jobs(self):
        for index, status in enumerate(
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS),
            start=1,
        ):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.assign(report)
                self.client.force_login(self.technician)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/job_detail.html",
                )
                self.assertContains(
                    response,
                    f'class="report-status-badge report-status-badge--{status}"',
                )
                self.assertContains(response, report.get_status_display())

    def test_other_technician_gets_404(self):
        for index, status in enumerate(
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS),
            start=1,
        ):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.assign(report, self.technician)
                self.client.force_login(self.other_technician)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 404)

    def test_unassigned_reports_return_404(self):
        for index, status in enumerate(
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS),
            start=1,
        ):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.client.force_login(self.technician)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 404)

    def test_non_current_statuses_return_404_even_when_assigned(self):
        statuses = (
            Report.Status.REPORTED,
            Report.Status.VERIFIED,
            Report.Status.RESOLVED,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )

        for index, status in enumerate(statuses, start=1):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.assign(report)
                self.client.force_login(self.technician)

                response = self.client.get(self.detail_url(report))

                self.assertEqual(response.status_code, 404)

    def test_reassigned_report_is_only_visible_to_latest_technician(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.assign(report, self.other_technician)

        self.client.force_login(self.technician)
        old_response = self.client.get(self.detail_url(report))
        self.assertEqual(old_response.status_code, 404)

        self.client.force_login(self.other_technician)
        new_response = self.client.get(self.detail_url(report))
        self.assertEqual(new_response.status_code, 200)
        self.assertContains(new_response, report.reference)

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.technician)

        response = self.client.get(
            reverse("technician-job-detail", args=["KWP-ZZZZZZZZ"])
        )

        self.assertEqual(response.status_code, 404)

    def test_job_detail_displays_job_water_point_and_no_private_data(self):
        report = self.create_report(
            1,
            status=Report.Status.IN_PROGRESS,
            category=Report.Category.BROKEN_PUMP,
            description="Pump handle is broken\nand water is not flowing.",
            reporter_phone="+254799999999",
        )
        assignment = self.assign(report, assigned_by=self.admin)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f"Job {report.reference} | Kilifi WaterPoint",
        )
        self.assertContains(
            response,
            f'<a class="back-link" href="{reverse("technician-jobs")}">',
        )
        self.assertContains(response, "Back to my jobs")
        self.assertContains(response, report.reference)
        self.assertContains(
            response,
            'class="report-status-badge report-status-badge--in_progress"',
        )
        self.assertContains(response, "In progress")
        self.assertContains(response, "Broken pump")
        self.assertContains(response, "Pump handle is broken")
        self.assertContains(response, "and water is not flowing.")
        self.assertContains(response, "<time ")
        self.assertEqual(
            response.context["report"].current_assigned_at,
            assignment.assigned_at,
        )
        self.assertContains(response, self.water_point.name)
        self.assertContains(response, self.water_point.ward.name)
        self.assertContains(response, "Faulty")
        self.assertContains(
            response,
            f"{self.water_point.latitude}, {self.water_point.longitude}",
        )
        self.assertContains(response, "No photo was attached to this report.")
        self.assertNotContains(response, "<img")
        self.assertNotContains(response, report.reporter_phone)
        self.assertNotContains(response, "Reporter phone")
        self.assertNotContains(response, "Status history")
        self.assertNotContains(response, "Rejection reason")

    def test_job_detail_displays_photo_with_accessible_alt_text(self):
        report = self.create_report(
            1,
            photo="report_photos/2026/12/demo.png",
        )
        self.assign(report)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(report))

        self.assertContains(response, "<img")
        self.assertContains(
            response,
            'src="/media/report_photos/2026/12/demo.png"',
        )
        self.assertContains(
            response,
            f'alt="Photo attached to report {report.reference}"',
        )
        self.assertNotContains(
            response,
            "No photo was attached to this report.",
        )

    def test_inactive_water_point_job_remains_visible_to_assigned_technician(
        self,
    ):
        report = self.create_report(
            1,
            water_point=self.inactive_point,
        )
        self.assign(report)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, report.reference)
        self.assertContains(response, self.inactive_point.name)
        self.assertContains(response, self.inactive_point.ward.name)
        self.assertContains(response, "Working")
        self.assertContains(
            response,
            "This water point is inactive and hidden from public pages.",
        )
        self.assertNotContains(
            response,
            f'href="{reverse("waterpoint-detail", args=[self.inactive_point.pk])}"',
        )

    def test_job_detail_renders_single_marker_leaflet_map_with_fallback(self):
        report = self.create_report(1)
        self.assign(report)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(report))

        self.assertContains(response, 'id="job-map"')
        self.assertContains(response, 'role="region"')
        self.assertContains(
            response,
            f'aria-label="Map showing location of {self.water_point.name}"',
        )
        self.assertContains(response, 'data-latitude="-3.604800"')
        self.assertContains(response, 'data-longitude="39.846200"')
        self.assertContains(
            response,
            f'data-label="{self.water_point.name}"',
        )
        self.assertContains(response, 'data-status="Faulty"')
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.css")
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.js")
        self.assertContains(response, "js/job-detail-map.js")
        self.assertContains(response, "<noscript>")
        self.assertContains(
            response,
            "JavaScript is required to view the interactive map.",
        )
        self.assertContains(response, "View location on OpenStreetMap")
        self.assertContains(
            response,
            "openstreetmap.org/?mlat=-3.604800&amp;mlon=39.846200",
        )

    def test_job_map_script_uses_osm_attribution_and_single_marker(self):
        script = (
            settings.BASE_DIR / "static" / "js" / "job-detail-map.js"
        ).read_text()

        self.assertIn("job-map", script)
        self.assertIn("latitude", script)
        self.assertIn("longitude", script)
        self.assertIn("L.map(", script)
        self.assertIn("L.marker(", script)
        self.assertIn("tileLayer", script)
        self.assertIn("OpenStreetMap", script)
        self.assertIn("attribution", script)
        self.assertIn("referrerPolicy", script)
        self.assertIn("strict-origin-when-cross-origin", script)
        self.assertIn("bindPopup", script)
        self.assertIn("openPopup", script)

    def test_job_detail_query_count_is_constant(self):
        report = self.create_report(1)
        self.assign(report)
        self.client.force_login(self.technician)

        # Session lookup, authenticated user, report with related water point.
        with self.assertNumQueries(3):
            response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report"].pk, report.pk)

    def test_job_detail_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".job-detail__header", css)
        self.assertIn(".job-detail__section", css)
        self.assertIn(".job-detail__facts", css)
        self.assertIn(".job-detail__description", css)
        self.assertIn(".job-detail__map", css)
        self.assertIn(".job-detail__photo", css)
        self.assertIn(".job-map__popup", css)
        self.assertIn("a.job-item__reference", css)
