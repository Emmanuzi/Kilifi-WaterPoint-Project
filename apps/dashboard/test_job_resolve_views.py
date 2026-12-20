from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Assignment, Report, ReportUpdate
from apps.reports.services import REPAIR_NOTE_ERROR, TRANSITION_ERROR
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class JobResolveTests(TestCase):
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
        cls.admin = User.objects.create_user(
            username="job-resolve-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="job-resolve-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            first_name="Juma",
            last_name="Ali",
        )
        cls.other_technician = User.objects.create_user(
            username="job-resolve-other",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="job-resolve-superuser",
            email="job-resolve-superuser@example.com",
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
            "status": Report.Status.IN_PROGRESS,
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

    def resolve_url(self, report):
        return reverse("technician-job-resolve", args=[report.reference])

    def jobs_url(self):
        return reverse("technician-jobs")

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_resolve_url_name(self):
        report = self.create_report(1)

        self.assertEqual(
            self.resolve_url(report),
            f"/dashboard/jobs/{report.reference}/resolve/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        report = self.create_report(1)
        path = self.resolve_url(report)

        response = self.client.post(path, {"note": "Repaired the pump."})

        self.assert_redirects_to_login(response, path)

    def test_administrator_and_superuser_are_forbidden(self):
        report = self.create_report(1)
        self.assign(report)

        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.post(
                    self.resolve_url(report),
                    {"note": "Repaired the pump."},
                )

                self.assertEqual(response.status_code, 403)
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.IN_PROGRESS)
                self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_get_request_returns_405_for_technician(self):
        report = self.create_report(1)
        self.assign(report)
        self.client.force_login(self.technician)

        response = self.client.get(self.resolve_url(report))

        self.assertEqual(response.status_code, 405)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.technician)
        path = reverse("technician-job-resolve", args=["KWP-ZZZZZZZZ"])

        response = self.client.post(path, {"note": "Repaired the pump."})

        self.assertEqual(response.status_code, 404)

    def test_other_technician_cannot_resolve_job(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.other_technician)

        response = self.client.post(
            self.resolve_url(report),
            {"note": "Repaired the pump."},
        )

        self.assertEqual(response.status_code, 404)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_unassigned_report_cannot_be_resolved(self):
        report = self.create_report(1)
        self.client.force_login(self.technician)

        response = self.client.post(
            self.resolve_url(report),
            {"note": "Repaired the pump."},
        )

        self.assertEqual(response.status_code, 404)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_non_current_statuses_return_404(self):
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

                response = self.client.post(
                    self.resolve_url(report),
                    {"note": "Repaired the pump."},
                )

                self.assertEqual(response.status_code, 404)
                report.refresh_from_db()
                self.assertEqual(report.status, status)
                self.assertEqual(
                    ReportUpdate.objects.filter(report=report).count(),
                    0,
                )

    def test_reassigned_job_cannot_be_resolved_by_previous_technician(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.assign(report, self.other_technician)

        self.client.force_login(self.technician)
        old_response = self.client.post(
            self.resolve_url(report),
            {"note": "Repaired the pump."},
        )
        self.assertEqual(old_response.status_code, 404)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)

        self.client.force_login(self.other_technician)
        new_response = self.client.post(
            self.resolve_url(report),
            {"note": "Repaired the pump."},
            follow=True,
        )
        self.assertRedirects(new_response, self.jobs_url())
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)
        self.assertEqual(
            ReportUpdate.objects.get(report=report).changed_by,
            self.other_technician,
        )

    def test_assigned_technician_can_resolve_job_with_trimmed_note(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.post(
            self.resolve_url(report),
            {"note": "  Replaced the pump handle.  \n"},
            follow=True,
        )

        self.assertRedirects(response, self.jobs_url())
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.IN_PROGRESS)
        self.assertEqual(update.to_status, Report.Status.RESOLVED)
        self.assertEqual(update.changed_by, self.technician)
        self.assertEqual(update.note, "Replaced the pump handle.")
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)
        self.assertContains(response, f"Job {report.reference} resolved.")
        self.assertContains(response, "site-message--success")
        self.assertEqual(list(response.context["page_obj"]), [])

    def test_missing_repair_note_is_rejected(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.post(self.resolve_url(report), {"note": ""})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/job_detail.html")
        self.assertContains(response, REPAIR_NOTE_ERROR)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_whitespace_only_repair_note_is_rejected(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.post(
            self.resolve_url(report),
            {"note": "   \n\t  "},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/job_detail.html")
        self.assertContains(response, REPAIR_NOTE_ERROR)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_invalid_status_rerenders_detail_with_error(self):
        report = self.create_report(1, status=Report.Status.ASSIGNED)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.post(
            self.resolve_url(report),
            {"note": "Replaced the pump seal."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/job_detail.html")
        self.assertContains(response, TRANSITION_ERROR)
        self.assertContains(response, "site-message--error")
        self.assertContains(response, report.reference)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_service_error_rerenders_detail_with_error_and_preserves_note(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        with patch(
            "apps.dashboard.views.transition_report",
            side_effect=ValidationError("Could not save the repair note."),
        ):
            response = self.client.post(
                self.resolve_url(report),
                {"note": "  Replaced the pump seal.  "},
            )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/job_detail.html")
        self.assertContains(response, "Could not save the repair note.")
        self.assertContains(response, "site-message--error")
        self.assertContains(response, "Replaced the pump seal.")
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_invalid_status_with_missing_note_shows_form_error(self):
        report = self.create_report(1, status=Report.Status.ASSIGNED)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.post(self.resolve_url(report), {"note": ""})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/job_detail.html")
        self.assertContains(response, REPAIR_NOTE_ERROR)
        self.assertContains(response, "site-message--error")
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_job_detail_shows_resolve_form_only_for_in_progress_jobs(self):
        in_progress_report = self.create_report(1)
        self.assign(in_progress_report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.get(self.detail_url(in_progress_report))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.resolve_url(in_progress_report))
        self.assertContains(response, "Repair note")
        self.assertContains(response, "Resolve job")
        self.assertContains(response, "csrfmiddlewaretoken", count=2)

        assigned_report = self.create_report(2, status=Report.Status.ASSIGNED)
        self.assign(assigned_report, self.technician)
        response = self.client.get(self.detail_url(assigned_report))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.resolve_url(assigned_report))
        self.assertNotContains(response, "Repair note")
        self.assertNotContains(response, "Resolve job")
        self.assertContains(response, "Start work")
