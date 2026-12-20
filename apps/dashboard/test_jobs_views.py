from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Assignment, Report
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class MyJobsTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            is_active=True,
        )
        cls.second_point = WaterPoint.objects.create(
            name="Kibokoni Spring",
            ward=cls.ward,
            latitude=Decimal("-3.601000"),
            longitude=Decimal("39.844000"),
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
            username="jobs-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="jobs-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            first_name="Juma",
            last_name="Ali",
        )
        cls.other_technician = User.objects.create_user(
            username="other-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="jobs-superuser",
            email="jobs-superuser@example.com",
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

    def assign(self, report, technician, *, assigned_by=None):
        return Assignment.objects.create(
            report=report,
            technician=technician,
            assigned_by=assigned_by or self.admin,
        )

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(
            parse_qs(parsed.query),
            {"next": [original_path]},
        )

    def test_jobs_url_name(self):
        self.assertEqual(
            reverse("technician-jobs"),
            "/dashboard/jobs/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        response = self.client.get(reverse("technician-jobs"))

        self.assert_redirects_to_login(response, "/dashboard/jobs/")

    def test_anonymous_redirect_preserves_query_string(self):
        full_path = "/dashboard/jobs/?page=2"

        response = self.client.get(full_path)

        self.assert_redirects_to_login(response, full_path)

    def test_administrator_and_superuser_are_forbidden(self):
        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.get(reverse("technician-jobs"))

                self.assertEqual(response.status_code, 403)

    def test_technician_can_access_my_jobs(self):
        self.client.force_login(self.technician)

        response = self.client.get(reverse("technician-jobs"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/my_jobs.html")
        self.assertContains(response, "My jobs")
        self.assertContains(response, "My jobs | Kilifi WaterPoint")

    def test_shows_only_current_technicians_assigned_and_in_progress_jobs(
        self,
    ):
        reports_by_status = {}
        for index, (status, _label) in enumerate(
            Report.Status.choices,
            start=1,
        ):
            report = self.create_report(index, status=status)
            self.assign(report, self.technician)
            reports_by_status[status] = report

        other_report = self.create_report(
            20,
            status=Report.Status.ASSIGNED,
        )
        self.assign(other_report, self.other_technician)
        self.create_report(21, status=Report.Status.VERIFIED)

        self.client.force_login(self.technician)
        response = self.client.get(reverse("technician-jobs"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {report.pk for report in response.context["page_obj"]},
            {
                reports_by_status[Report.Status.ASSIGNED].pk,
                reports_by_status[Report.Status.IN_PROGRESS].pk,
            },
        )
        for report in response.context["page_obj"]:
            self.assertContains(response, report.reference)
        self.assertNotContains(response, other_report.reference)
        for status, report in reports_by_status.items():
            if status not in (
                Report.Status.ASSIGNED,
                Report.Status.IN_PROGRESS,
            ):
                self.assertNotContains(response, report.reference)

    def test_reassigned_report_is_only_visible_to_latest_technician(self):
        report = self.create_report(1, status=Report.Status.ASSIGNED)
        first_assignment = self.assign(report, self.technician)
        second_assignment = self.assign(report, self.other_technician)

        self.client.force_login(self.technician)
        old_response = self.client.get(reverse("technician-jobs"))
        self.assertEqual(list(old_response.context["page_obj"]), [])
        self.assertContains(
            old_response,
            "You have no assigned jobs right now.",
        )
        self.assertNotContains(old_response, report.reference)

        self.client.force_login(self.other_technician)
        new_response = self.client.get(reverse("technician-jobs"))
        self.assertEqual(
            list(new_response.context["page_obj"]),
            [report],
        )
        self.assertContains(new_response, report.reference)
        self.assertEqual(
            report.assignments.count(),
            2,
        )
        self.assertEqual(
            set(report.assignments.values_list("pk", flat=True)),
            {first_assignment.pk, second_assignment.pk},
        )

    def test_jobs_are_ordered_by_newest_current_assignment(self):
        first = self.create_report(1)
        self.assign(first, self.technician)
        second = self.create_report(2)
        self.assign(second, self.technician)
        third = self.create_report(3)
        self.assign(third, self.technician)

        self.client.force_login(self.technician)
        response = self.client.get(reverse("technician-jobs"))

        self.assertEqual(
            list(response.context["page_obj"]),
            [third, second, first],
        )
        content = response.content.decode()
        self.assertLess(
            content.index(third.reference),
            content.index(second.reference),
        )
        self.assertLess(
            content.index(second.reference),
            content.index(first.reference),
        )

    def test_jobs_paginate_at_twenty_and_preserve_ordering(self):
        reports = []
        for index in range(1, 26):
            report = self.create_report(index)
            self.assign(report, self.technician)
            reports.append(report)

        self.client.force_login(self.technician)
        first_page = self.client.get(reverse("technician-jobs"))
        second_page = self.client.get(
            reverse("technician-jobs"),
            {"page": 2},
        )

        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(
            [report.reference for report in first_page.context["page_obj"]],
            [report.reference for report in reversed(reports[5:])],
        )
        self.assertContains(first_page, 'href="?page=2"')
        self.assertContains(first_page, "Page 1 of 2")
        self.assertNotContains(first_page, ">Previous</a>")

        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(
            [report.reference for report in second_page.context["page_obj"]],
            [report.reference for report in reversed(reports[:5])],
        )
        self.assertContains(second_page, "Page 2 of 2")
        self.assertContains(second_page, 'href="?page=1"')
        self.assertNotContains(second_page, ">Next</a>")

    def test_invalid_page_numbers_are_handled(self):
        for index in range(1, 26):
            report = self.create_report(index)
            self.assign(report, self.technician)
        self.client.force_login(self.technician)

        invalid = self.client.get(
            reverse("technician-jobs"),
            {"page": "not-a-number"},
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertEqual(invalid.context["page_obj"].number, 1)

        out_of_range = self.client.get(
            reverse("technician-jobs"),
            {"page": 999},
        )
        self.assertEqual(out_of_range.status_code, 200)
        self.assertEqual(out_of_range.context["page_obj"].number, 2)
        self.assertEqual(len(out_of_range.context["page_obj"]), 5)

    def test_empty_state_when_technician_has_no_current_jobs(self):
        other_report = self.create_report(1, status=Report.Status.ASSIGNED)
        self.assign(other_report, self.other_technician)

        self.client.force_login(self.technician)
        response = self.client.get(reverse("technician-jobs"))

        self.assertContains(response, "You have no assigned jobs right now.")
        self.assertNotContains(response, other_report.reference)

    def test_jobs_show_required_fields_without_private_data(self):
        report = self.create_report(
            1,
            status=Report.Status.IN_PROGRESS,
            category=Report.Category.BROKEN_PUMP,
            description="Private description text",
            reporter_phone="+254799999999",
            water_point=self.second_point,
        )
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.get(reverse("technician-jobs"))

        self.assertContains(response, report.reference)
        self.assertContains(response, self.second_point.name)
        self.assertContains(response, "Broken pump")
        self.assertContains(response, "In progress")
        self.assertContains(
            response,
            'class="report-status-badge report-status-badge--in_progress"',
        )
        self.assertContains(response, "<time ")
        self.assertNotContains(response, report.reporter_phone)
        self.assertNotContains(response, report.description)

    def test_inactive_water_point_jobs_remain_visible_to_assigned_technician(
        self,
    ):
        report = self.create_report(
            1,
            water_point=self.inactive_point,
            status=Report.Status.ASSIGNED,
        )
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.get(reverse("technician-jobs"))

        self.assertContains(response, report.reference)
        self.assertContains(response, self.inactive_point.name)

    def test_jobs_query_count_does_not_grow_with_job_count(self):
        for index in range(1, 13):
            report = self.create_report(index)
            self.assign(report, self.technician)
        self.client.force_login(self.technician)

        # Session lookup, authenticated user, paginator count, selected page.
        with self.assertNumQueries(4):
            response = self.client.get(reverse("technician-jobs"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"]), 12)

    def test_job_references_link_to_detail_page(self):
        report = self.create_report(1)
        self.assign(report, self.technician)
        self.client.force_login(self.technician)

        response = self.client.get(reverse("technician-jobs"))

        detail_url = reverse(
            "technician-job-detail",
            args=[report.reference],
        )
        self.assertContains(
            response,
            f'<a class="job-item__reference" href="{detail_url}">{report.reference}</a>',
        )

    def test_jobs_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".job-list", css)
        self.assertIn(".job-item", css)
        self.assertIn(".job-item__details", css)
