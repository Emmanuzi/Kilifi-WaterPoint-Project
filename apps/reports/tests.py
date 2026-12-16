from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.waterpoints.models import Ward, WaterPoint

from .models import Report


class ReportModelTests(TestCase):
    """Cover the Report model fields, choices, constraints and ordering."""

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.800000"),
        )

    def make_report(self, **overrides):
        data = {
            "reference": "KWP-ABCDEFGH",
            "water_point": self.water_point,
            "category": Report.Category.NO_WATER,
            "description": "No water from the borehole since morning.",
            "reporter_phone": "0712345678",
        }
        data.update(overrides)
        return Report(**data)

    def create_report(self, **overrides):
        report = self.make_report(**overrides)
        report.save()
        return report

    def test_defaults(self):
        report = self.create_report()

        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(report.rejection_reason, "")
        self.assertEqual(report.photo.name, "")
        self.assertIsNotNone(report.created_at)
        self.assertIsNotNone(report.updated_at)

    def test_category_choices(self):
        self.assertEqual(
            list(Report.Category.choices),
            [
                ("no_water", "No water"),
                ("broken_pump", "Broken pump"),
                ("contaminated", "Contaminated"),
                ("other", "Other"),
            ],
        )

    def test_status_choices(self):
        self.assertEqual(
            list(Report.Status.choices),
            [
                ("reported", "Reported"),
                ("verified", "Verified"),
                ("assigned", "Assigned"),
                ("in_progress", "In progress"),
                ("resolved", "Resolved"),
                ("closed", "Closed"),
                ("rejected", "Rejected"),
            ],
        )

    def test_str_returns_reference(self):
        report = self.make_report(reference="KWP-ABCDEFGH")

        self.assertEqual(str(report), "KWP-ABCDEFGH")

    def test_reference_is_unique(self):
        self.create_report()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_report(description="Duplicate reference")

    def test_water_point_with_reports_cannot_be_deleted(self):
        self.create_report()

        with self.assertRaises(ProtectedError):
            self.water_point.delete()

    def test_water_point_relation(self):
        report = self.create_report()

        self.assertEqual(report.water_point, self.water_point)
        self.assertEqual(list(self.water_point.reports.all()), [report])

    def test_default_ordering_is_newest_first(self):
        older = self.create_report(reference="KWP-AAAAAAAA")
        newer = self.create_report(reference="KWP-BBBBBBBB")
        now = timezone.now()
        Report.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(days=1)
        )
        Report.objects.filter(pk=newer.pk).update(created_at=now)

        self.assertEqual(list(Report.objects.all()), [newer, older])

    def test_reference_field_configuration(self):
        field = Report._meta.get_field("reference")

        self.assertEqual(field.max_length, 12)
        self.assertTrue(field.unique)
        self.assertFalse(field.editable)

    def test_reference_longer_than_12_characters_fails_full_clean(self):
        report = self.make_report(reference="KWP-" + "A" * 9)

        with self.assertRaises(ValidationError) as context:
            report.full_clean()

        self.assertIn("reference", context.exception.message_dict)

    def test_reporter_phone_accepts_kenyan_formats(self):
        field = Report._meta.get_field("reporter_phone")

        for phone in (
            "+254712345678",
            "+254112345678",
            "0712345678",
            "0112345678",
        ):
            with self.subTest(phone=phone):
                self.assertEqual(field.clean(phone, None), phone)

    def test_reporter_phone_rejects_other_formats(self):
        field = Report._meta.get_field("reporter_phone")

        for phone in ("712345678", "254712345678", "+254812345678", "0812345678"):
            with self.subTest(phone=phone):
                with self.assertRaises(ValidationError):
                    field.clean(phone, None)

    def test_invalid_category_fails_full_clean(self):
        report = self.make_report(category="leak")

        with self.assertRaises(ValidationError) as context:
            report.full_clean()

        self.assertIn("category", context.exception.message_dict)

    def test_invalid_status_fails_full_clean(self):
        report = self.make_report(status="pending")

        with self.assertRaises(ValidationError) as context:
            report.full_clean()

        self.assertIn("status", context.exception.message_dict)

    def test_valid_report_passes_full_clean(self):
        self.make_report().full_clean()

    def test_photo_field_configuration(self):
        field = Report._meta.get_field("photo")

        self.assertEqual(field.upload_to, "report_photos/%Y/%m/")
        self.assertEqual(field.max_length, 255)
        self.assertTrue(field.blank)

    def test_field_max_lengths(self):
        self.assertEqual(Report._meta.get_field("category").max_length, 20)
        self.assertEqual(Report._meta.get_field("status").max_length, 20)
        self.assertEqual(Report._meta.get_field("reporter_phone").max_length, 20)

    def test_meta_ordering_and_indexes(self):
        self.assertEqual(Report._meta.ordering, ["-created_at"])
        self.assertEqual(
            [
                (index.fields, index.name)
                for index in Report._meta.indexes
            ],
            [
                (["status"], "report_status_idx"),
                (["created_at"], "report_created_at_idx"),
                (["reporter_phone"], "report_reporter_phone_idx"),
            ],
        )
