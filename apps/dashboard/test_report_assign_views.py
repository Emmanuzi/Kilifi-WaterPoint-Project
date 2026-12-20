from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Assignment, Report, ReportUpdate
from apps.reports.services import (
    ASSIGNMENT_STATUS_ERROR,
    ASSIGNMENT_TECHNICIAN_ERROR,
)
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class ReportAssignViewTests(TestCase):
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
            username="assign-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.superuser = User.objects.create_superuser(
            username="assign-superuser",
            email="assign-superuser@example.com",
            password=cls.password,
            first_name="Said",
            last_name="Omar",
        )
        cls.technician = User.objects.create_user(
            username="tech-b",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            first_name="Zainab",
            last_name="Ali",
        )
        cls.other_technician = User.objects.create_user(
            username="alpha-tech",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.inactive_technician = User.objects.create_user(
            username="inactive-tech",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            is_active=False,
            first_name="Aaron",
            last_name="Beta",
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
            "status": Report.Status.VERIFIED,
        }
        data.update(overrides)
        return Report.objects.create(**data)

    def detail_url(self, report):
        return reverse("admin-report-detail", args=[report.reference])

    def assign_url(self, report):
        return reverse("admin-report-assign", args=[report.reference])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_assign_url_name(self):
        report = self.create_report(1)

        self.assertEqual(
            self.assign_url(report),
            f"/dashboard/reports/{report.reference}/assign/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        report = self.create_report(1)
        path = self.assign_url(report)

        response = self.client.post(
            path,
            {"technician": self.technician.pk},
        )

        self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden(self):
        report = self.create_report(1)
        self.client.force_login(self.technician)

        response = self.client.post(
            self.assign_url(report),
            {"technician": self.technician.pk},
        )

        self.assertEqual(response.status_code, 403)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(Assignment.objects.count(), 0)

    def test_get_request_returns_405_for_administrator(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.assign_url(report))

        self.assertEqual(response.status_code, 405)

    def test_unknown_reference_returns_404(self):
        self.client.force_login(self.admin)
        path = reverse("admin-report-assign", args=["KWP-ZZZZZZZZ"])

        response = self.client.post(path, {"technician": self.technician.pk})

        self.assertEqual(response.status_code, 404)

    def test_assign_form_lists_only_active_technicians_by_display_name(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        field = response.context["assign_form"].fields["technician"]
        self.assertEqual(
            list(field.queryset),
            [self.other_technician, self.technician],
        )
        self.assertEqual(
            [(str(value), label) for value, label in field.choices],
            [
                ("", "Select a technician"),
                (str(self.other_technician.pk), "alpha-tech"),
                (str(self.technician.pk), "Zainab Ali"),
            ],
        )
        self.assertContains(response, 'name="technician"')
        self.assertContains(response, "alpha-tech")
        self.assertContains(response, "Zainab Ali")
        self.assertNotContains(response, "Aaron Beta")
        self.assertNotContains(response, "Said Omar")

    def test_administrator_can_assign_verified_report(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.post(
            self.assign_url(report),
            {"technician": self.technician.pk},
            follow=True,
        )

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        assignment = Assignment.objects.get(report=report)
        self.assertEqual(assignment.technician, self.technician)
        self.assertEqual(assignment.assigned_by, self.admin)
        self.assertIsNotNone(assignment.assigned_at)
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.VERIFIED)
        self.assertEqual(update.to_status, Report.Status.ASSIGNED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertContains(
            response,
            f"Report {report.reference} assigned to Zainab Ali.",
        )
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Current technician")
        self.assertContains(response, "Zainab Ali")
        self.assertContains(response, "Assigned by")
        self.assertContains(response, "Amina Juma")
        self.assertContains(response, "Assignment history")
        self.assertContains(response, "assignment-history__badge")
        self.assertContains(response, "Reassign technician")

    def test_superuser_can_assign_verified_report(self):
        report = self.create_report(1)
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.assign_url(report),
            {"technician": self.other_technician.pk},
            follow=True,
        )

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        assignment = Assignment.objects.get(report=report)
        self.assertEqual(assignment.technician, self.other_technician)
        self.assertEqual(assignment.assigned_by, self.superuser)
        self.assertContains(
            response,
            f"Report {report.reference} assigned to alpha-tech.",
        )

    def test_administrator_can_reassign_assigned_report_with_history(self):
        report = self.create_report(1, status=Report.Status.ASSIGNED)
        first_assignment = Assignment.objects.create(
            report=report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.assign_url(report),
            {"technician": self.other_technician.pk},
            follow=True,
        )

        self.assertRedirects(response, self.detail_url(report))
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        self.assertEqual(report.assignments.count(), 2)
        second_assignment = Assignment.objects.exclude(
            pk=first_assignment.pk
        ).get(report=report)
        self.assertEqual(second_assignment.technician, self.other_technician)
        self.assertEqual(second_assignment.assigned_by, self.superuser)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)
        self.assertEqual(
            response.context["current_assignment"],
            second_assignment,
        )
        self.assertEqual(
            set(response.context["assignments"]),
            {first_assignment, second_assignment},
        )
        self.assertContains(response, "alpha-tech")
        self.assertContains(response, "Zainab Ali")
        self.assertContains(response, "Said Omar")
        self.assertContains(response, "Amina Juma")
        self.assertContains(response, "assignment-history__item", count=2)

    def test_blank_technician_rerenders_with_form_error(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.post(self.assign_url(report), {})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/report_detail.html")
        self.assertContains(response, ASSIGNMENT_TECHNICIAN_ERROR)
        self.assertIn(
            "technician",
            response.context["assign_form"].errors,
        )
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(Assignment.objects.count(), 0)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_invalid_technician_choices_are_rejected_by_form(self):
        choices = (
            self.admin.pk,
            self.superuser.pk,
            self.inactive_technician.pk,
            999999,
        )

        for index, technician_id in enumerate(choices, start=1):
            with self.subTest(technician_id=technician_id):
                report = self.create_report(index)
                self.client.force_login(self.admin)

                response = self.client.post(
                    self.assign_url(report),
                    {"technician": technician_id},
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, ASSIGNMENT_TECHNICIAN_ERROR)
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.VERIFIED)
                self.assertEqual(
                    Assignment.objects.filter(report=report).count(),
                    0,
                )
                self.assertEqual(
                    ReportUpdate.objects.filter(report=report).count(),
                    0,
                )

    def test_disallowed_statuses_reject_assignment_with_service_error(self):
        statuses = (
            Report.Status.REPORTED,
            Report.Status.IN_PROGRESS,
            Report.Status.RESOLVED,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )

        for index, status in enumerate(statuses, start=1):
            with self.subTest(status=status):
                report = self.create_report(index, status=status)
                self.client.force_login(self.admin)

                response = self.client.post(
                    self.assign_url(report),
                    {"technician": self.technician.pk},
                )

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/report_detail.html",
                )
                self.assertContains(response, ASSIGNMENT_STATUS_ERROR)
                self.assertContains(response, "site-message--error")
                report.refresh_from_db()
                self.assertEqual(report.status, status)
                self.assertEqual(
                    Assignment.objects.filter(report=report).count(),
                    0,
                )

    def test_reassignment_after_work_started_is_rejected(self):
        report = self.create_report(1, status=Report.Status.IN_PROGRESS)
        existing_assignment = Assignment.objects.create(
            report=report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        self.client.force_login(self.admin)

        response = self.client.post(
            self.assign_url(report),
            {"technician": self.other_technician.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ASSIGNMENT_STATUS_ERROR)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)
        self.assertEqual(report.assignments.count(), 1)
        self.assertEqual(
            report.assignments.get().pk,
            existing_assignment.pk,
        )

    def test_blank_technician_on_processed_report_still_shows_error(self):
        report = self.create_report(
            1,
            status=Report.Status.REPORTED,
        )
        self.client.force_login(self.admin)

        response = self.client.post(self.assign_url(report), {})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ASSIGNMENT_TECHNICIAN_ERROR)
        self.assertContains(response, "site-message--error")

    def test_detail_shows_assignment_controls_only_when_assignable(self):
        no_assignment_report = self.create_report(
            1,
            status=Report.Status.REPORTED,
        )
        self.client.force_login(self.admin)
        response = self.client.get(self.detail_url(no_assignment_report))
        self.assertNotContains(response, self.assign_url(no_assignment_report))
        self.assertNotContains(response, 'name="technician"')
        self.assertContains(
            response,
            "No technician has been assigned to this report yet.",
        )

        verified_report = self.create_report(
            2,
            status=Report.Status.VERIFIED,
        )
        response = self.client.get(self.detail_url(verified_report))
        self.assertContains(response, self.assign_url(verified_report))
        self.assertContains(response, 'name="technician"')
        self.assertContains(response, "Assign technician")
        self.assertNotContains(response, "Reassign technician")

        assigned_report = self.create_report(
            3,
            status=Report.Status.ASSIGNED,
        )
        Assignment.objects.create(
            report=assigned_report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        response = self.client.get(self.detail_url(assigned_report))
        self.assertContains(response, self.assign_url(assigned_report))
        self.assertContains(response, 'name="technician"')
        self.assertContains(response, "Reassign technician")

        for offset, status in enumerate(
            (
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
                Report.Status.CLOSED,
                Report.Status.REJECTED,
            ),
            start=4,
        ):
            with self.subTest(status=status):
                report = self.create_report(offset, status=status)
                response = self.client.get(self.detail_url(report))
                self.assertNotContains(response, self.assign_url(report))
                self.assertNotContains(response, 'name="technician"')
                self.assertNotContains(response, "Assign technician")
                self.assertNotContains(response, "Reassign technician")

    def test_detail_displays_current_assignment_and_full_history(self):
        report = self.create_report(1, status=Report.Status.ASSIGNED)
        first_assignment = Assignment.objects.create(
            report=report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        second_assignment = Assignment.objects.create(
            report=report,
            technician=self.other_technician,
            assigned_by=self.superuser,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["current_assignment"],
            second_assignment,
        )
        self.assertEqual(
            list(response.context["assignments"]),
            [second_assignment, first_assignment],
        )
        self.assertContains(response, "Current technician")
        self.assertContains(response, "alpha-tech")
        self.assertContains(response, "Zainab Ali")
        self.assertContains(response, "Assignment history")
        self.assertContains(response, "assignment-history__item", count=2)
        self.assertContains(response, "Amina Juma")
        self.assertContains(response, "Said Omar")

    def test_detail_shows_assign_form_without_csrf_missing(self):
        report = self.create_report(1)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(report))

        self.assertContains(response, "csrfmiddlewaretoken", count=2)
        self.assertContains(
            response,
            f'action="{self.assign_url(report)}"',
        )

    def test_assignment_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".report-assignment__form", css)
        self.assertIn(".report-assignment__history", css)
        self.assertIn(".assignment-history", css)
        self.assertIn(".assignment-history__badge", css)
        self.assertIn(".assignment-history__meta", css)
