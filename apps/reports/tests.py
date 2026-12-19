import io
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from apps.waterpoints.models import Ward, WaterPoint
from apps.waterpoints.validators import validate_photo

from .models import Assignment, Report, ReportUpdate

User = get_user_model()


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

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (2, 2), color="green").save(buffer, format=image_format)
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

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
        self.assertIn(validate_photo, field.validators)

    def test_photo_is_optional(self):
        self.make_report().full_clean()

    def test_photo_accepts_valid_image(self):
        report = self.make_report(photo=self.make_image())

        report.full_clean()

    def test_photo_rejects_content_that_is_not_an_image(self):
        report = self.make_report(
            photo=SimpleUploadedFile(
                "photo.png",
                b"not an image",
                content_type="image/png",
            )
        )

        with self.assertRaises(ValidationError) as context:
            report.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_disallowed_image_format(self):
        report = self.make_report(
            photo=self.make_image(image_format="GIF", filename="photo.gif")
        )

        with self.assertRaises(ValidationError) as context:
            report.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_oversized_file(self):
        with patch("apps.waterpoints.validators.MAX_PHOTO_SIZE", 10):
            report = self.make_report(photo=self.make_image())

            with self.assertRaises(ValidationError) as context:
                report.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_images_with_too_many_pixels(self):
        with patch("apps.waterpoints.validators.MAX_IMAGE_PIXELS", 1):
            report = self.make_report(photo=self.make_image())

            with self.assertRaises(ValidationError) as context:
                report.full_clean()

        self.assertIn("photo", context.exception.message_dict)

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


class ReportUpdateModelTests(TestCase):
    """Cover the append-only ReportUpdate status history."""

    password = "Zx9-quiet-harbor-42"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.800000"),
        )
        cls.report = Report.objects.create(
            reference="KWP-ABCDEFGH",
            water_point=cls.water_point,
            category=Report.Category.NO_WATER,
            description="No water from the borehole since morning.",
            reporter_phone="0712345678",
        )
        cls.user = User.objects.create_user(
            username="history-user",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )

    def make_update(self, **overrides):
        data = {
            "report": self.report,
            "from_status": "",
            "to_status": Report.Status.REPORTED,
            "changed_by": None,
            "note": "",
        }
        data.update(overrides)
        return ReportUpdate(**data)

    def create_update(self, **overrides):
        update = self.make_update(**overrides)
        update.save()
        return update

    def test_defaults(self):
        update = self.create_update()

        self.assertEqual(update.from_status, "")
        self.assertEqual(update.to_status, Report.Status.REPORTED)
        self.assertIsNone(update.changed_by)
        self.assertEqual(update.note, "")
        self.assertIsNotNone(update.created_at)

    def test_from_status_blank_allowed(self):
        self.make_update(from_status="").full_clean()

    def test_changed_by_may_be_null(self):
        update = self.create_update(changed_by=None)

        self.assertIsNone(update.changed_by)

    def test_changed_by_relation(self):
        update = self.create_update(
            from_status=Report.Status.REPORTED,
            to_status=Report.Status.VERIFIED,
            changed_by=self.user,
        )

        self.assertEqual(update.changed_by, self.user)
        self.assertEqual(list(self.user.report_updates.all()), [update])

    def test_deleting_user_sets_changed_by_to_null(self):
        user = User.objects.create_user(
            username="temporary-history-user",
            password=self.password,
            role=User.Role.ADMINISTRATOR,
        )
        update = self.create_update(changed_by=user)

        user.delete()
        update.refresh_from_db()

        self.assertIsNone(update.changed_by)
        self.assertTrue(ReportUpdate.objects.filter(pk=update.pk).exists())

    def test_deleting_report_cascades_updates(self):
        update = self.create_update()

        self.report.delete()

        self.assertFalse(ReportUpdate.objects.filter(pk=update.pk).exists())

    def test_default_ordering_is_chronological(self):
        older = self.create_update(to_status=Report.Status.REPORTED)
        newer = self.create_update(
            from_status=Report.Status.REPORTED,
            to_status=Report.Status.VERIFIED,
        )
        now = timezone.now()
        ReportUpdate.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(days=1)
        )
        ReportUpdate.objects.filter(pk=newer.pk).update(created_at=now)

        self.assertEqual(list(ReportUpdate.objects.all()), [older, newer])

    def test_status_choices(self):
        self.assertEqual(
            list(ReportUpdate._meta.get_field("from_status").choices),
            list(Report.Status.choices),
        )
        self.assertEqual(
            list(ReportUpdate._meta.get_field("to_status").choices),
            list(Report.Status.choices),
        )

    def test_invalid_from_status_fails_full_clean(self):
        update = self.make_update(from_status="pending")

        with self.assertRaises(ValidationError) as context:
            update.full_clean()

        self.assertIn("from_status", context.exception.message_dict)

    def test_invalid_to_status_fails_full_clean(self):
        update = self.make_update(to_status="pending")

        with self.assertRaises(ValidationError) as context:
            update.full_clean()

        self.assertIn("to_status", context.exception.message_dict)

    def test_to_status_is_required(self):
        update = self.make_update(to_status="")

        with self.assertRaises(ValidationError) as context:
            update.full_clean()

        self.assertIn("to_status", context.exception.message_dict)

    def test_note_is_optional(self):
        self.make_update(note="").full_clean()

    def test_str_contains_reference_and_transition(self):
        update = self.make_update(
            from_status=Report.Status.REPORTED,
            to_status=Report.Status.VERIFIED,
        )

        self.assertIn(self.report.reference, str(update))
        self.assertIn("reported", str(update))
        self.assertIn("verified", str(update))

    def test_field_configuration(self):
        report_field = ReportUpdate._meta.get_field("report")
        changed_by_field = ReportUpdate._meta.get_field("changed_by")
        note_field = ReportUpdate._meta.get_field("note")
        created_at_field = ReportUpdate._meta.get_field("created_at")

        self.assertIs(report_field.remote_field.on_delete, models.CASCADE)
        self.assertEqual(report_field.remote_field.related_name, "updates")
        self.assertIs(changed_by_field.remote_field.on_delete, models.SET_NULL)
        self.assertTrue(changed_by_field.null)
        self.assertTrue(changed_by_field.blank)
        self.assertEqual(
            changed_by_field.remote_field.related_name, "report_updates"
        )
        self.assertTrue(note_field.blank)
        self.assertTrue(created_at_field.auto_now_add)
        self.assertEqual(ReportUpdate._meta.ordering, ["created_at"])


class AssignmentModelTests(TestCase):
    """Cover the Assignment model relations, ordering and deletion behaviour."""

    password = "Zx9-quiet-harbor-42"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.water_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.800000"),
        )
        cls.report = Report.objects.create(
            reference="KWP-ASSIGNED",
            water_point=cls.water_point,
            category=Report.Category.NO_WATER,
            description="No water from the borehole since morning.",
            reporter_phone="0712345678",
        )
        cls.technician = User.objects.create_user(
            username="assignment-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.admin = User.objects.create_user(
            username="assignment-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )

    def make_assignment(self, **overrides):
        data = {
            "report": self.report,
            "technician": self.technician,
            "assigned_by": self.admin,
        }
        data.update(overrides)
        return Assignment(**data)

    def create_assignment(self, **overrides):
        assignment = self.make_assignment(**overrides)
        assignment.save()
        return assignment

    def test_relations(self):
        assignment = self.create_assignment()

        self.assertEqual(assignment.report, self.report)
        self.assertEqual(assignment.technician, self.technician)
        self.assertEqual(assignment.assigned_by, self.admin)
        self.assertEqual(list(self.report.assignments.all()), [assignment])
        self.assertEqual(list(self.technician.assignments.all()), [assignment])
        self.assertEqual(list(self.admin.assignments_made.all()), [assignment])

    def test_assigned_at_is_set(self):
        assignment = self.create_assignment()

        self.assertIsNotNone(assignment.assigned_at)

    def test_multiple_assignments_are_preserved(self):
        first = self.create_assignment()
        second = self.create_assignment()

        self.assertEqual(self.report.assignments.count(), 2)
        self.assertEqual(
            set(self.report.assignments.values_list("pk", flat=True)),
            {first.pk, second.pk},
        )

    def test_ordering_is_newest_first(self):
        first = self.create_assignment()
        second = self.create_assignment()
        now = timezone.now()
        Assignment.objects.filter(pk=first.pk).update(
            assigned_at=now - timedelta(days=1)
        )
        Assignment.objects.filter(pk=second.pk).update(assigned_at=now)

        self.assertEqual(list(self.report.assignments.all()), [second, first])

    def test_ordering_uses_id_when_timestamps_tie(self):
        first = self.create_assignment()
        second = self.create_assignment()
        now = timezone.now()
        Assignment.objects.filter(pk__in=[first.pk, second.pk]).update(
            assigned_at=now
        )

        self.assertEqual(list(self.report.assignments.all()), [second, first])

    def test_deleting_technician_is_protected(self):
        self.create_assignment()

        with self.assertRaises(ProtectedError):
            self.technician.delete()

    def test_deleting_assigned_by_is_protected(self):
        self.create_assignment()

        with self.assertRaises(ProtectedError):
            self.admin.delete()

    def test_deleting_report_cascades_assignments(self):
        assignment = self.create_assignment()

        self.report.delete()

        self.assertFalse(Assignment.objects.filter(pk=assignment.pk).exists())

    def test_no_status_or_completed_at_fields(self):
        field_names = {field.name for field in Assignment._meta.get_fields()}

        for field_name in ("status", "completed_at"):
            with self.subTest(field_name=field_name):
                self.assertNotIn(field_name, field_names)

    def test_str_contains_reference_and_technician(self):
        assignment = self.make_assignment()

        self.assertIn(self.report.reference, str(assignment))
        self.assertIn(self.technician.username, str(assignment))

    def test_field_configuration(self):
        report_field = Assignment._meta.get_field("report")
        technician_field = Assignment._meta.get_field("technician")
        assigned_by_field = Assignment._meta.get_field("assigned_by")
        assigned_at_field = Assignment._meta.get_field("assigned_at")

        self.assertIs(report_field.remote_field.on_delete, models.CASCADE)
        self.assertEqual(report_field.remote_field.related_name, "assignments")
        self.assertIs(technician_field.remote_field.on_delete, models.PROTECT)
        self.assertEqual(
            technician_field.remote_field.related_name, "assignments"
        )
        self.assertIs(assigned_by_field.remote_field.on_delete, models.PROTECT)
        self.assertEqual(
            assigned_by_field.remote_field.related_name, "assignments_made"
        )
        self.assertTrue(assigned_at_field.auto_now_add)
        self.assertEqual(Assignment._meta.ordering, ["-assigned_at", "-id"])
