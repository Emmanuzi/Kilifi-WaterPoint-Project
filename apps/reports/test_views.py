import re
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from apps.waterpoints.models import Ward, WaterPoint

from .models import Report


class ReportFormPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.later_point = WaterPoint.objects.create(
            name="Zeta Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            is_active=True,
        )
        cls.first_point = WaterPoint.objects.create(
            name="Alpha Well",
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

    def test_report_form_url(self):
        self.assertEqual(reverse("report-create"), "/reports/new/")

    def test_form_renders_publicly_with_fields_categories_and_api_hooks(self):
        response = self.client.get(reverse("report-create"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "reports/report_form.html")
        self.assertContains(response, "Report a fault")
        self.assertContains(response, 'id="report-form"')
        self.assertContains(response, 'data-api-url="/api/reports/"')
        self.assertContains(response, 'action="/api/reports/"')
        self.assertContains(response, 'data-confirmation-url-base="/reports/submitted/"')
        self.assertContains(response, 'name="water_point"')
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="description"')
        self.assertContains(response, 'name="photo"')
        self.assertContains(response, 'name="reporter_phone"')
        self.assertContains(response, 'type="file"')
        self.assertContains(response, 'accept="image/jpeg,image/png,image/webp"')
        self.assertContains(response, 'type="tel"')
        self.assertContains(response, "Report a fault | Kilifi WaterPoint")
        self.assertContains(response, "js/report-form.js")

        for value, label in Report.Category.choices:
            self.assertContains(
                response,
                f'<option value="{value}">{label}</option>',
            )

    def test_form_lists_only_active_water_points_ordered_by_name(self):
        response = self.client.get(reverse("report-create"))
        content = response.content.decode()

        self.assertContains(response, self.first_point.name)
        self.assertContains(response, self.later_point.name)
        self.assertNotContains(response, self.inactive_point.name)
        self.assertNotContains(response, f'value="{self.inactive_point.pk}"')

        first_index = content.index(self.first_point.name)
        later_index = content.index(self.later_point.name)
        self.assertLess(first_index, later_index)

    def test_water_point_query_prefills_matching_active_point(self):
        response = self.client.get(
            reverse("report-create"),
            {"water_point": self.first_point.pk},
        )

        self.assertContains(
            response,
            f'<option value="{self.first_point.pk}" selected>',
        )
        self.assertNotContains(
            response,
            f'<option value="{self.later_point.pk}" selected>',
        )
        self.assertEqual(
            response.context["selected_water_point_id"],
            self.first_point.pk,
        )

    def test_prefill_ignores_inactive_missing_and_invalid_water_points(self):
        cases = (
            self.inactive_point.pk,
            999999,
            "not-a-number",
            "",
        )
        for value in cases:
            with self.subTest(value=value):
                response = self.client.get(
                    reverse("report-create"),
                    {"water_point": value},
                )

                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.context["selected_water_point_id"])
                self.assertContains(
                    response,
                    '<option value="" disabled selected>',
                )
                self.assertNotContains(
                    response,
                    f'<option value="{self.inactive_point.pk}"',
                )

    def test_noscript_message_explains_javascript_requirement(self):
        response = self.client.get(reverse("report-create"))

        self.assertContains(response, "<noscript>")
        self.assertContains(
            response,
            "JavaScript is required to submit a fault report.",
        )

    def test_form_marks_required_fields_and_accessible_labels(self):
        response = self.client.get(reverse("report-create"))
        content = response.content.decode()

        for field in (
            "id_water_point",
            "id_category",
            "id_description",
            "id_photo",
            "id_reporter_phone",
        ):
            self.assertIn(f'for="{field}"', content)
            self.assertIn(f'id="{field}"', content)

        for field in (
            "water_point",
            "category",
            "description",
            "reporter_phone",
        ):
            self.assertIn(f'name="{field}"', content)
            field_pattern = (
                rf'<(?:select|textarea|input)[^>]*name="{field}"[^>]*required'
                rf'|<(?:select|textarea|input)[^>]*required[^>]*name="{field}"'
            )
            self.assertRegex(content, field_pattern)

        photo_tag = re.search(
            r'<input[^>]*name="photo"[^>]*>',
            content,
            re.DOTALL,
        )
        self.assertIsNotNone(photo_tag)
        self.assertNotIn("required", photo_tag.group(0))

    def test_form_script_submits_multipart_to_api_and_redirects(self):
        script = (settings.BASE_DIR / "static" / "js" / "report-form.js").read_text()

        self.assertIn("FormData", script)
        self.assertIn("/api/reports/", script)
        self.assertIn("report-form", script)
        self.assertIn("report-submit", script)
        self.assertIn("report-form-status", script)
        self.assertIn("report-retry", script)
        self.assertIn("data-error-for", script)
        self.assertIn("/reports/submitted/", script)
        self.assertIn("window.location.assign", script)
        self.assertIn("method: \"POST\"", script)
        self.assertIn("photo", script)
        self.assertIn("photoInput.files", script)
        self.assertIn("response.status === 201", script)
        self.assertIn("response.status === 400", script)
        self.assertIn("Submitting report", script)
        self.assertIn("Could not submit your report", script)
        self.assertIn("reportValidity", script)

    def test_report_form_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".report-form", css)
        self.assertIn(".form-field", css)
        self.assertIn(".form-help", css)
        self.assertIn(".form-error", css)
        self.assertIn(".report-status--error", css)
        self.assertIn(".report-status--success", css)


class EmptyReportFormPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        WaterPoint.objects.create(
            name="Inactive Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            is_active=False,
        )

    def test_empty_state_shown_when_no_active_water_points_exist(self):
        response = self.client.get(reverse("report-create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "report-empty")
        self.assertContains(
            response,
            "No active water points are available to report right now.",
        )
        self.assertNotContains(response, 'id="report-form"')
        self.assertNotContains(response, "Inactive Borehole")
        self.assertContains(response, 'href="/map/"')


class ReportConfirmationPageTests(TestCase):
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
        cls.report = Report.objects.create(
            reference="KWP-ABCDEFGH",
            water_point=cls.water_point,
            category=Report.Category.NO_WATER,
            description="Private details about the fault.",
            reporter_phone="+254712345678",
        )

    def test_confirmation_url(self):
        self.assertEqual(
            reverse("report-confirmation", args=[self.report.reference]),
            f"/reports/submitted/{self.report.reference}/",
        )

    def test_valid_reference_renders_public_confirmation_page(self):
        response = self.client.get(
            reverse("report-confirmation", args=[self.report.reference])
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "reports/report_confirmation.html")
        self.assertContains(response, "Report received")
        self.assertContains(response, "Thank you for reporting this fault")
        self.assertContains(response, "Your report reference")
        self.assertContains(response, self.report.reference)
        self.assertContains(
            response,
            f'data-report-reference>{self.report.reference}</p>',
        )
        self.assertContains(response, "Keep your reference safe")
        self.assertContains(response, "phone number you used")
        self.assertContains(response, "What happens next")
        self.assertContains(response, "Report tracking will be available soon")
        self.assertContains(response, 'href="/map/"')
        self.assertContains(response, 'href="/"')
        self.assertContains(response, "Submit another report")

    def test_malformed_references_return_404(self):
        malformed_references = (
            "KWP-ABCDEFG",
            "KWP-ABCDEFGHI",
            "kwp-ABCDEFGH",
            "ABC-ABCDEFGH",
            "KWP-ABCDEFG0",
            "KWP-ABCDEFGI",
            "KWP-ABCDEFG1",
            "KWP-ABCDE-GH",
        )

        for reference in malformed_references:
            with self.subTest(reference=reference):
                response = self.client.get(
                    reverse("report-confirmation", args=[reference])
                )

                self.assertEqual(response.status_code, 404)

    def test_confirmation_page_does_not_expose_private_report_data(self):
        response = self.client.get(
            reverse("report-confirmation", args=[self.report.reference])
        )

        self.assertNotContains(response, self.report.reporter_phone)
        self.assertNotContains(response, "0712345678")
        self.assertNotContains(response, self.report.description)
        self.assertNotContains(response, "Private details about the fault")
        self.assertNotContains(response, "reporter_phone")
        self.assertNotContains(response, "status history")
        self.assertNotIn("report", response.context)
        self.assertEqual(response.context["reference"], self.report.reference)

    def test_confirmation_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".confirmation-card", css)
        self.assertIn(".confirmation-eyebrow", css)
        self.assertIn(".reference-panel", css)
        self.assertIn(".reference-panel__value", css)
        self.assertIn(".confirmation-steps", css)
        self.assertIn("clamp(", css)
