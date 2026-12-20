from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.reports.models import Report
from apps.waterpoints.models import Ward, WaterPoint

User = get_user_model()


class ReportQueueTests(TestCase):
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
            username="queue-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="queue-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="queue-superuser",
            email="queue-superuser@example.com",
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

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(
            parse_qs(parsed.query),
            {"next": [original_path]},
        )

    def test_queue_url_name(self):
        self.assertEqual(
            reverse("admin-report-queue"),
            "/dashboard/reports/",
        )

    def test_anonymous_request_redirects_to_login_with_next(self):
        response = self.client.get(reverse("admin-report-queue"))

        self.assert_redirects_to_login(
            response,
            "/dashboard/reports/",
        )

    def test_anonymous_redirect_preserves_query_string(self):
        full_path = "/dashboard/reports/?status=reported&page=2"

        response = self.client.get(full_path)

        self.assert_redirects_to_login(response, full_path)

    def test_technician_is_forbidden(self):
        self.client.force_login(self.technician)

        response = self.client.get(reverse("admin-report-queue"))

        self.assertEqual(response.status_code, 403)

    def test_administrator_and_superuser_can_access_queue(self):
        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.get(reverse("admin-report-queue"))

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/report_queue.html",
                )
                self.assertContains(response, "Reports queue")
                self.assertContains(
                    response,
                    "Reports queue | Kilifi WaterPoint",
                )

    def test_queue_lists_all_statuses_newest_first_without_private_fields(
        self,
    ):
        first = self.create_report(
            1,
            status=Report.Status.REPORTED,
            description="Private description alpha",
            reporter_phone="+254700000001",
        )
        second = self.create_report(
            2,
            status=Report.Status.IN_PROGRESS,
            description="Private description beta",
            reporter_phone="+254700000002",
            water_point=self.second_point,
            category=Report.Category.BROKEN_PUMP,
        )
        third = self.create_report(
            3,
            status=Report.Status.REJECTED,
            description="Private description gamma",
            reporter_phone="+254700000003",
        )

        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin-report-queue"))

        self.assertEqual(response.status_code, 200)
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
        self.assertContains(response, "Misufini Borehole")
        self.assertContains(response, "Kibokoni Spring")
        self.assertContains(response, "Broken pump")
        self.assertContains(response, "In progress")
        self.assertContains(response, "Rejected")
        self.assertContains(
            response,
            'class="report-status-badge report-status-badge--in_progress"',
        )
        for report in (first, second, third):
            self.assertNotContains(response, report.reporter_phone)
            self.assertNotContains(response, report.description)

    def test_each_valid_status_filter_shows_only_matching_reports(self):
        reports_by_status = {}
        for index, (status, _label) in enumerate(
            Report.Status.choices,
            start=1,
        ):
            reports_by_status[status] = self.create_report(
                index,
                status=status,
            )

        self.client.force_login(self.admin)
        for status, report in reports_by_status.items():
            with self.subTest(status=status):
                response = self.client.get(
                    reverse("admin-report-queue"),
                    {"status": status},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["status_filter"], status)
                self.assertEqual(
                    list(response.context["page_obj"]),
                    [report],
                )
                self.assertContains(
                    response,
                    f'<option value="{status}" selected>',
                )
                self.assertContains(
                    response,
                    'href="/dashboard/reports/">Clear</a>',
                )
                for other_status, other_report in reports_by_status.items():
                    if other_status != status:
                        self.assertNotContains(response, other_report.reference)

    def test_blank_and_unknown_status_filters_show_all_reports(self):
        reports = [
            self.create_report(1, status=Report.Status.REPORTED),
            self.create_report(2, status=Report.Status.CLOSED),
        ]
        self.client.force_login(self.admin)

        for params in ({"status": ""}, {"status": "unknown"}, {}):
            with self.subTest(params=params):
                response = self.client.get(
                    reverse("admin-report-queue"),
                    params,
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["status_filter"], "")
                self.assertEqual(
                    list(response.context["page_obj"]),
                    list(reversed(reports)),
                )
                self.assertNotContains(response, ">Clear</a>")

    def test_queue_paginates_at_twenty_and_preserves_ordering(self):
        reports = [self.create_report(index) for index in range(1, 26)]

        self.client.force_login(self.admin)
        first_page = self.client.get(reverse("admin-report-queue"))
        second_page = self.client.get(
            reverse("admin-report-queue"),
            {"page": 2},
        )

        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(
            list(first_page.context["page_obj"]),
            list(reversed(reports[5:])),
        )
        self.assertEqual(
            [report.reference for report in first_page.context["page_obj"]],
            [report.reference for report in reversed(reports[5:])],
        )
        self.assertContains(
            first_page,
            f'href="?page=2"',
        )
        self.assertContains(first_page, "Page 1 of 2")
        self.assertNotContains(first_page, ">Previous</a>")

        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(
            [report.reference for report in second_page.context["page_obj"]],
            [report.reference for report in reversed(reports[:5])],
        )
        self.assertContains(second_page, "Page 2 of 2")
        self.assertContains(second_page, f'href="?page=1"')
        self.assertNotContains(second_page, ">Next</a>")

    def test_pagination_links_preserve_status_filter(self):
        for index in range(1, 23):
            self.create_report(index, status=Report.Status.REPORTED)
        for index in range(23, 26):
            self.create_report(index, status=Report.Status.VERIFIED)

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("admin-report-queue"),
            {"status": "reported"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].paginator.count, 22)
        self.assertEqual(response.context["page_obj"].paginator.num_pages, 2)
        self.assertContains(response, 'href="?page=2&amp;status=reported"')

        second_page = self.client.get(
            reverse("admin-report-queue"),
            {"status": "reported", "page": 2},
        )
        self.assertEqual(
            second_page.context["page_obj"].paginator.count,
            22,
        )
        self.assertContains(
            second_page,
            'href="?page=1&amp;status=reported"',
        )

    def test_invalid_page_numbers_are_handled(self):
        reports = [self.create_report(index) for index in range(1, 26)]
        self.client.force_login(self.admin)

        invalid = self.client.get(
            reverse("admin-report-queue"),
            {"page": "not-a-number"},
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertEqual(invalid.context["page_obj"].number, 1)

        out_of_range = self.client.get(
            reverse("admin-report-queue"),
            {"page": 999},
        )
        self.assertEqual(out_of_range.status_code, 200)
        self.assertEqual(out_of_range.context["page_obj"].number, 2)
        self.assertEqual(
            len(out_of_range.context["page_obj"]),
            len(reports) - 20,
        )

    def test_empty_states_for_no_reports_and_no_filter_matches(self):
        self.client.force_login(self.admin)

        empty = self.client.get(reverse("admin-report-queue"))
        self.assertContains(empty, "No reports have been submitted yet.")
        self.assertNotContains(empty, "No reports match this status.")

        self.create_report(1, status=Report.Status.REPORTED)
        no_match = self.client.get(
            reverse("admin-report-queue"),
            {"status": "rejected"},
        )
        self.assertContains(no_match, "No reports match this status.")
        self.assertNotContains(no_match, "No reports have been submitted yet.")

    def test_inactive_water_point_reports_remain_visible_to_staff(self):
        report = self.create_report(
            1,
            water_point=self.inactive_point,
            status=Report.Status.REPORTED,
        )
        self.client.force_login(self.admin)

        response = self.client.get(reverse("admin-report-queue"))

        self.assertContains(response, report.reference)
        self.assertContains(response, self.inactive_point.name)

    def test_queue_query_count_does_not_grow_with_report_count(self):
        for index in range(1, 13):
            self.create_report(index)
        self.client.force_login(self.admin)

        # Session lookup, authenticated user, paginator count, selected page.
        with self.assertNumQueries(4):
            response = self.client.get(reverse("admin-report-queue"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"]), 12)

    def test_queue_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".queue-filters", css)
        self.assertIn(".queue-list", css)
        self.assertIn(".queue-item", css)
        self.assertIn(".queue-empty", css)
        self.assertIn(".pagination", css)
        self.assertIn(".report-status-badge--reported", css)
