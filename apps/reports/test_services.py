import io
import os
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from apps.accounts.models import KENYAN_PHONE_VALIDATOR
from apps.waterpoints.models import Ward, WaterPoint

from .models import Report, ReportUpdate
from .services import (
    REFERENCE_ALPHABET,
    create_report,
    generate_report_reference,
    get_report_for_tracking,
    normalize_kenyan_phone,
)


class NormalizeKenyanPhoneTests(SimpleTestCase):
    def test_normalizes_supported_formats_to_e164(self):
        cases = (
            ("0712345678", "+254712345678"),
            ("0112345678", "+254112345678"),
            ("+254712345678", "+254712345678"),
            ("+254112345678", "+254112345678"),
        )

        for phone, expected in cases:
            with self.subTest(phone=phone):
                self.assertEqual(normalize_kenyan_phone(phone), expected)

    def test_is_idempotent(self):
        for phone in (
            "0712345678",
            "0112345678",
            "+254712345678",
            "+254112345678",
        ):
            with self.subTest(phone=phone):
                normalized = normalize_kenyan_phone(phone)
                self.assertEqual(
                    normalize_kenyan_phone(normalized),
                    normalized,
                )

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(
            normalize_kenyan_phone("  0712345678 \t"),
            "+254712345678",
        )

    def test_normalized_values_pass_the_model_validator(self):
        for phone in (
            "0712345678",
            "0112345678",
            "+254712345678",
            "+254112345678",
        ):
            with self.subTest(phone=phone):
                normalized = normalize_kenyan_phone(phone)
                KENYAN_PHONE_VALIDATOR(normalized)

    def test_rejects_invalid_values(self):
        invalid_values = (
            None,
            712345678,
            "",
            "   ",
            "712345678",
            "254712345678",
            "+25471234567",
            "+2547123456789",
            "071234567",
            "07123456789",
            "0812345678",
            "0212345678",
            "+254812345678",
            "07123abc78",
            "+254 712345678",
            "07-1234-5678",
        )

        for value in invalid_values:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    normalize_kenyan_phone(value)

    def test_error_message_documents_supported_formats(self):
        with self.assertRaisesMessage(
            ValidationError,
            "Enter a Kenyan mobile number in the format",
        ):
            normalize_kenyan_phone("12345")


class ReportCreationServiceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp()
        cls._override_media_root = override_settings(MEDIA_ROOT=cls._media_root)
        cls._override_media_root.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override_media_root.disable()
        shutil.rmtree(cls._media_root, ignore_errors=True)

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
        cls.inactive_water_point = WaterPoint.objects.create(
            name="Old Misufini Well",
            ward=cls.ward,
            latitude=Decimal("-3.599200"),
            longitude=Decimal("39.844300"),
            is_active=False,
        )

    def create(self, **overrides):
        data = {
            "water_point": self.water_point,
            "category": Report.Category.NO_WATER,
            "description": "No water since morning.",
            "reporter_phone": "0712345678",
        }
        data.update(overrides)
        return create_report(**data)

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (2, 2), color="green").save(buffer, format=image_format)
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

    def test_creates_reported_report_with_reference_phone_and_history(self):
        report = self.create()

        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(report.rejection_reason, "")
        self.assertRegex(report.reference, r"^KWP-[A-HJ-NP-Z2-9]{8}$")
        self.assertEqual(len(report.reference), 12)
        self.assertEqual(report.reporter_phone, "+254712345678")
        self.assertEqual(report.water_point, self.water_point)
        self.assertEqual(report.description, "No water since morning.")

        updates = list(report.updates.all())
        self.assertEqual(len(updates), 1)
        update = updates[0]
        self.assertEqual(update.from_status, "")
        self.assertEqual(update.to_status, Report.Status.REPORTED)
        self.assertIsNone(update.changed_by)
        self.assertEqual(update.note, "")

    def test_strips_description_whitespace(self):
        report = self.create(description="  No water since morning.  ")

        self.assertEqual(report.description, "No water since morning.")

    def test_normalizes_01_phone_numbers(self):
        report = self.create(reporter_phone="0112345678")

        self.assertEqual(report.reporter_phone, "+254112345678")

    def test_generate_report_reference_uses_approved_alphabet(self):
        for _ in range(25):
            reference = generate_report_reference()

            self.assertRegex(reference, r"^KWP-[A-HJ-NP-Z2-9]{8}$")
            self.assertEqual(len(reference), 12)
            self.assertTrue(set(reference[4:]).issubset(set(REFERENCE_ALPHABET)))

    def test_retries_reference_collision(self):
        existing = self.create()

        with patch(
            "apps.reports.services.generate_report_reference",
            side_effect=[existing.reference, "KWP-BBBBBBBB"],
        ):
            report = self.create(description="Second report")

        self.assertEqual(report.reference, "KWP-BBBBBBBB")
        self.assertEqual(Report.objects.count(), 2)
        self.assertEqual(ReportUpdate.objects.count(), 2)

    def test_raises_after_reference_attempts_are_exhausted(self):
        existing = self.create()

        with (
            patch(
                "apps.reports.services.generate_report_reference",
                return_value=existing.reference,
            ),
            patch("apps.reports.services.REFERENCE_MAX_ATTEMPTS", 2),
        ):
            with self.assertRaisesMessage(
                ValidationError,
                "Could not create a unique report reference",
            ):
                self.create(description="Second report")

        self.assertEqual(Report.objects.count(), 1)
        self.assertEqual(ReportUpdate.objects.count(), 1)

    def test_rejects_inactive_water_point(self):
        with self.assertRaises(ValidationError) as context:
            self.create(water_point=self.inactive_water_point)

        self.assertIn("water_point", context.exception.message_dict)
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_missing_water_point(self):
        with self.assertRaises(ValidationError) as context:
            self.create(water_point=None)

        self.assertIn("water_point", context.exception.message_dict)
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_blank_description(self):
        for description in ("", "   ", None):
            with self.subTest(description=description):
                with self.assertRaises(ValidationError) as context:
                    self.create(description=description)

                self.assertIn("description", context.exception.message_dict)
                self.assertEqual(Report.objects.count(), 0)

    def test_rejects_invalid_category(self):
        with self.assertRaises(ValidationError) as context:
            self.create(category="leak")

        self.assertIn("category", context.exception.message_dict)
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_invalid_phone(self):
        with self.assertRaises(ValidationError):
            self.create(reporter_phone="12345")

        self.assertEqual(Report.objects.count(), 0)

    def test_accepts_optional_photo(self):
        report = self.create(photo=self.make_image())

        self.assertTrue(report.photo.name.startswith("report_photos/"))
        self.assertTrue(os.path.exists(report.photo.path))

    def test_rejects_invalid_photo(self):
        photo = SimpleUploadedFile(
            "photo.png",
            b"not an image",
            content_type="image/png",
        )

        with self.assertRaises(ValidationError) as context:
            self.create(photo=photo)

        self.assertIn("photo", context.exception.message_dict)
        self.assertEqual(Report.objects.count(), 0)

    def test_rolls_back_report_when_history_creation_fails(self):
        with patch(
            "apps.reports.services.ReportUpdate.objects.create",
            side_effect=RuntimeError("history failed"),
        ):
            with self.assertRaises(RuntimeError):
                self.create()

        self.assertEqual(Report.objects.count(), 0)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_reported_status_does_not_change_water_point_status(self):
        self.create()

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)


class ReportTrackingServiceTests(TestCase):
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
            description="No water since morning.",
            reporter_phone="+254712345678",
        )
        cls.other_report = Report.objects.create(
            reference="KWP-BCDEFGHJ",
            water_point=cls.water_point,
            category=Report.Category.BROKEN_PUMP,
            description="Pump is broken.",
            reporter_phone="+254712345678",
        )

    def test_returns_matching_report_for_reference_and_phone(self):
        report = get_report_for_tracking(
            reference="KWP-ABCDEFGH",
            reporter_phone="0712345678",
        )

        self.assertEqual(report, self.report)

    def test_accepts_supported_phone_formats(self):
        for phone in (
            "0712345678",
            "+254712345678",
            " 0712345678 ",
        ):
            with self.subTest(phone=phone):
                report = get_report_for_tracking(
                    reference="KWP-ABCDEFGH",
                    reporter_phone=phone,
                )
                self.assertEqual(report, self.report)

    def test_normalizes_reference_case_and_whitespace(self):
        report = get_report_for_tracking(
            reference="  kwp-abcdefgh  ",
            reporter_phone="0712345678",
        )

        self.assertEqual(report, self.report)

    def test_returns_none_when_phone_does_not_match(self):
        self.assertIsNone(
            get_report_for_tracking(
                reference="KWP-ABCDEFGH",
                reporter_phone="0700000000",
            )
        )

    def test_returns_none_when_reference_does_not_match(self):
        self.assertIsNone(
            get_report_for_tracking(
                reference="KWP-ABCDEFGJ",
                reporter_phone="0712345678",
            )
        )

    def test_returns_none_for_malformed_or_missing_values(self):
        cases = (
            ("", "0712345678"),
            ("KWP-ABCDEFG", "0712345678"),
            ("KWP-ABCDEFGHI", "0712345678"),
            ("KWP-ABCDEFG0", "0712345678"),
            ("ABC-ABCDEFGH", "0712345678"),
            ("KWP-ABCDEFGH", ""),
            ("KWP-ABCDEFGH", "12345"),
            ("KWP-ABCDEFGH", None),
            (None, "0712345678"),
        )

        for reference, phone in cases:
            with self.subTest(reference=reference, phone=phone):
                self.assertIsNone(
                    get_report_for_tracking(
                        reference=reference,
                        reporter_phone=phone,
                    )
                )

    def test_returns_only_the_report_matching_both_credentials(self):
        report = get_report_for_tracking(
            reference="KWP-BCDEFGHJ",
            reporter_phone="0712345678",
        )

        self.assertEqual(report, self.other_report)

