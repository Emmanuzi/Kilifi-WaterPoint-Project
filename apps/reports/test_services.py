import io
import os
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from apps.accounts.models import KENYAN_PHONE_VALIDATOR
from apps.waterpoints.models import Ward, WaterPoint

from .models import Assignment, Report, ReportUpdate
from .services import (
    ALLOWED_TRANSITIONS,
    FAULTY_REPORT_STATUSES,
    REFERENCE_ALPHABET,
    assign_report,
    create_report,
    generate_report_reference,
    get_report_for_tracking,
    normalize_kenyan_phone,
    reconcile_water_point_status,
    transition_report,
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



class ReportTransitionServiceTests(TestCase):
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
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="administrator",
            password="StrongPassword123!",
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="technician",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
        )
        cls.other_technician = User.objects.create_user(
            username="other-technician",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
        )
        cls.inactive_admin = User.objects.create_user(
            username="inactive-administrator",
            password="StrongPassword123!",
            role=User.Role.ADMINISTRATOR,
            is_active=False,
        )

    def make_report(self, status=Report.Status.REPORTED, **overrides):
        data = {
            "reference": f"KWP-T{Report.objects.count():07d}",
            "water_point": self.water_point,
            "category": Report.Category.NO_WATER,
            "description": "No water since morning.",
            "reporter_phone": "+254712345678",
            "status": status,
        }
        data.update(overrides)
        return Report.objects.create(**data)

    def assign(self, report, technician=None, assigned_by=None):
        return Assignment.objects.create(
            report=report,
            technician=technician or self.technician,
            assigned_by=assigned_by or self.admin,
        )

    def test_allowed_transitions_match_the_report_lifecycle(self):
        self.assertEqual(
            ALLOWED_TRANSITIONS,
            {
                Report.Status.REPORTED: {
                    Report.Status.VERIFIED,
                    Report.Status.REJECTED,
                },
                Report.Status.VERIFIED: {Report.Status.ASSIGNED},
                Report.Status.ASSIGNED: {Report.Status.IN_PROGRESS},
                Report.Status.IN_PROGRESS: {Report.Status.RESOLVED},
                Report.Status.RESOLVED: {Report.Status.CLOSED},
                Report.Status.CLOSED: set(),
                Report.Status.REJECTED: set(),
            },
        )

    def test_administrator_can_verify_a_reported_report(self):
        report = self.make_report()

        result = transition_report(
            report, Report.Status.VERIFIED, actor=self.admin
        )

        self.assertEqual(result, report)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)

    def test_administrator_can_reject_with_a_trimmed_reason(self):
        report = self.make_report()

        transition_report(
            report,
            Report.Status.REJECTED,
            actor=self.admin,
            rejection_reason="  Duplicate report  ",
        )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REJECTED)
        self.assertEqual(report.rejection_reason, "Duplicate report")

    def test_administrator_can_assign_a_verified_report(self):
        report = self.make_report(status=Report.Status.VERIFIED)

        transition_report(report, Report.Status.ASSIGNED, actor=self.admin)

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)

    def test_assigned_technician_can_start_work(self):
        report = self.make_report(status=Report.Status.ASSIGNED)
        self.assign(report)

        transition_report(
            report, Report.Status.IN_PROGRESS, actor=self.technician
        )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)

    def test_assigned_technician_can_resolve_with_a_repair_note(self):
        report = self.make_report(status=Report.Status.IN_PROGRESS)
        self.assign(report)

        transition_report(
            report,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="  Replaced the pump seal.  ",
        )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.RESOLVED)

    def test_administrator_can_close_a_resolved_report(self):
        report = self.make_report(status=Report.Status.RESOLVED)

        transition_report(report, Report.Status.CLOSED, actor=self.admin)

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.CLOSED)

    def test_every_disallowed_transition_is_rejected(self):
        for from_status in Report.Status.values:
            for to_status in Report.Status.values:
                if to_status in ALLOWED_TRANSITIONS[from_status]:
                    continue
                with self.subTest(
                    from_status=from_status,
                    to_status=to_status,
                ):
                    report = self.make_report(status=from_status)
                    self.water_point.refresh_from_db()
                    water_point_status = self.water_point.status
                    initial_update_count = ReportUpdate.objects.filter(
                        report=report
                    ).count()

                    with self.assertRaises(ValidationError):
                        transition_report(
                            report,
                            to_status,
                            actor=self.admin,
                            note="Repair note",
                            rejection_reason="Rejection reason",
                        )

                    report.refresh_from_db()
                    self.water_point.refresh_from_db()
                    self.assertEqual(report.status, from_status)
                    self.assertEqual(report.rejection_reason, "")
                    self.assertEqual(
                        ReportUpdate.objects.filter(report=report).count(),
                        initial_update_count,
                    )
                    self.assertEqual(
                        self.water_point.status,
                        water_point_status,
                    )

    def test_unknown_source_and_target_statuses_are_rejected(self):
        report = self.make_report()
        with self.assertRaises(ValidationError):
            transition_report(report, "unknown", actor=self.admin)

        invalid_report = self.make_report(status="unknown")
        with self.assertRaises(ValidationError):
            transition_report(
                invalid_report,
                Report.Status.VERIFIED,
                actor=self.admin,
            )

        report.refresh_from_db()
        invalid_report.refresh_from_db()
        self.water_point.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(invalid_report.status, "unknown")
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertEqual(
            ReportUpdate.objects.filter(
                report__in=(report, invalid_report)
            ).count(),
            0,
        )

    def test_technician_cannot_verify_reject_assign_or_close(self):
        cases = (
            (Report.Status.REPORTED, Report.Status.VERIFIED, {}),
            (
                Report.Status.REPORTED,
                Report.Status.REJECTED,
                {"rejection_reason": "Duplicate report"},
            ),
            (Report.Status.VERIFIED, Report.Status.ASSIGNED, {}),
            (Report.Status.RESOLVED, Report.Status.CLOSED, {}),
        )

        for from_status, to_status, kwargs in cases:
            with self.subTest(
                from_status=from_status,
                to_status=to_status,
            ):
                report = self.make_report(status=from_status)

                with self.assertRaises(ValidationError):
                    transition_report(
                        report,
                        to_status,
                        actor=self.technician,
                        **kwargs,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, from_status)
                self.assertEqual(report.rejection_reason, "")

    def test_administrator_cannot_start_or_resolve_work(self):
        cases = (
            (
                Report.Status.ASSIGNED,
                Report.Status.IN_PROGRESS,
                {},
            ),
            (
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
                {"note": "Replaced the pump seal."},
            ),
        )

        for from_status, to_status, kwargs in cases:
            with self.subTest(
                from_status=from_status,
                to_status=to_status,
            ):
                report = self.make_report(status=from_status)
                self.assign(report)

                with self.assertRaises(ValidationError):
                    transition_report(
                        report,
                        to_status,
                        actor=self.admin,
                        **kwargs,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, from_status)

    def test_unauthenticated_inactive_and_unsaved_actors_are_rejected(self):
        User = get_user_model()
        unsaved_admin = User(
            username="unsaved-administrator",
            role=User.Role.ADMINISTRATOR,
        )
        actors = (None, AnonymousUser(), self.inactive_admin, unsaved_admin)

        for actor in actors:
            with self.subTest(actor=actor):
                report = self.make_report()

                with self.assertRaises(ValidationError):
                    transition_report(
                        report,
                        Report.Status.VERIFIED,
                        actor=actor,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.REPORTED)

    def test_technician_cannot_act_without_an_assignment(self):
        cases = (
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS, {}),
            (
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
                {"note": "Replaced the pump seal."},
            ),
        )

        for from_status, to_status, kwargs in cases:
            with self.subTest(to_status=to_status):
                report = self.make_report(status=from_status)

                with self.assertRaises(ValidationError):
                    transition_report(
                        report,
                        to_status,
                        actor=self.technician,
                        **kwargs,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, from_status)

    def test_another_technician_cannot_act_on_an_assigned_report(self):
        cases = (
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS, {}),
            (
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
                {"note": "Replaced the pump seal."},
            ),
        )

        for from_status, to_status, kwargs in cases:
            with self.subTest(to_status=to_status):
                report = self.make_report(status=from_status)
                self.assign(report, technician=self.technician)

                with self.assertRaises(ValidationError):
                    transition_report(
                        report,
                        to_status,
                        actor=self.other_technician,
                        **kwargs,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, from_status)

    def test_previous_assignee_cannot_act_after_reassignment(self):
        report = self.make_report(status=Report.Status.ASSIGNED)
        self.assign(report, technician=self.other_technician)
        self.assign(report, technician=self.technician)

        with self.assertRaises(ValidationError):
            transition_report(
                report,
                Report.Status.IN_PROGRESS,
                actor=self.other_technician,
            )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)

        report.status = Report.Status.IN_PROGRESS
        report.save()
        with self.assertRaises(ValidationError):
            transition_report(
                report,
                Report.Status.RESOLVED,
                actor=self.other_technician,
                note="Replaced the pump seal.",
            )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)

    def test_rejection_requires_a_non_blank_reason(self):
        for reason in ("", "   ", None):
            with self.subTest(reason=reason):
                report = self.make_report()

                with self.assertRaises(ValidationError) as context:
                    transition_report(
                        report,
                        Report.Status.REJECTED,
                        actor=self.admin,
                        rejection_reason=reason,
                    )

                self.assertIn(
                    "rejection_reason",
                    context.exception.message_dict,
                )
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.REPORTED)
                self.assertEqual(report.rejection_reason, "")

    def test_resolution_requires_a_non_blank_repair_note(self):
        for note in ("", "   ", None):
            with self.subTest(note=note):
                report = self.make_report(status=Report.Status.IN_PROGRESS)
                self.assign(report)

                with self.assertRaises(ValidationError) as context:
                    transition_report(
                        report,
                        Report.Status.RESOLVED,
                        actor=self.technician,
                        note=note,
                    )

                self.assertIn("note", context.exception.message_dict)
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.IN_PROGRESS)

    def test_unsaved_report_is_rejected(self):
        report = Report(
            reference="KWP-ABCDEFGH",
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="+254712345678",
        )

        with self.assertRaises(ValidationError):
            transition_report(
                report,
                Report.Status.VERIFIED,
                actor=self.admin,
            )

        self.assertEqual(report.status, Report.Status.REPORTED)

    def test_transition_logs_history_row_with_actor_timestamp_and_note(self):
        report = self.make_report()

        transition_report(
            report,
            Report.Status.VERIFIED,
            actor=self.admin,
            note="  Checked the pump.  ",
        )

        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.REPORTED)
        self.assertEqual(update.to_status, Report.Status.VERIFIED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "Checked the pump.")
        self.assertIsNotNone(update.created_at)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 1)

    def test_rejection_copies_trimmed_reason_to_history_note(self):
        report = self.make_report()

        transition_report(
            report,
            Report.Status.REJECTED,
            actor=self.admin,
            note="Ignored note",
            rejection_reason="  Duplicate report  ",
        )

        report.refresh_from_db()
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(report.rejection_reason, "Duplicate report")
        self.assertEqual(update.from_status, Report.Status.REPORTED)
        self.assertEqual(update.to_status, Report.Status.REJECTED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "Duplicate report")
        self.assertIsNotNone(update.created_at)

    def test_resolution_stores_trimmed_repair_note_in_history(self):
        report = self.make_report(status=Report.Status.IN_PROGRESS)
        self.assign(report)

        transition_report(
            report,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="  Replaced the pump seal.  ",
        )

        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.IN_PROGRESS)
        self.assertEqual(update.to_status, Report.Status.RESOLVED)
        self.assertEqual(update.changed_by, self.technician)
        self.assertEqual(update.note, "Replaced the pump seal.")
        self.assertIsNotNone(update.created_at)

    def test_full_lifecycle_appends_ordered_history_after_initial_row(self):
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )

        transition_report(
            report,
            Report.Status.VERIFIED,
            actor=self.admin,
            note="  Verified on site.  ",
        )
        transition_report(
            report,
            Report.Status.ASSIGNED,
            actor=self.admin,
        )
        self.assign(report, technician=self.technician)
        transition_report(
            report,
            Report.Status.IN_PROGRESS,
            actor=self.technician,
            note="  Started work.  ",
        )
        transition_report(
            report,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="  Replaced the seal.  ",
        )
        transition_report(
            report,
            Report.Status.CLOSED,
            actor=self.admin,
            note="  Confirmed working.  ",
        )

        updates = list(report.updates.all())
        self.assertEqual(len(updates), 6)
        self.assertEqual(
            [
                (update.from_status, update.to_status)
                for update in updates
            ],
            [
                ("", Report.Status.REPORTED),
                (Report.Status.REPORTED, Report.Status.VERIFIED),
                (Report.Status.VERIFIED, Report.Status.ASSIGNED),
                (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS),
                (Report.Status.IN_PROGRESS, Report.Status.RESOLVED),
                (Report.Status.RESOLVED, Report.Status.CLOSED),
            ],
        )
        self.assertEqual(
            [update.changed_by_id for update in updates],
            [
                None,
                self.admin.pk,
                self.admin.pk,
                self.technician.pk,
                self.technician.pk,
                self.admin.pk,
            ],
        )
        self.assertEqual(
            [update.note for update in updates],
            [
                "",
                "Verified on site.",
                "",
                "Started work.",
                "Replaced the seal.",
                "Confirmed working.",
            ],
        )
        self.assertTrue(all(update.created_at is not None for update in updates))

    def test_failed_validation_creates_no_history_row(self):
        report = self.make_report()

        with self.assertRaises(ValidationError):
            transition_report(
                report,
                Report.Status.REJECTED,
                actor=self.admin,
                rejection_reason="   ",
            )

        report.refresh_from_db()
        self.water_point.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(report.rejection_reason, "")
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_history_creation_failure_rolls_back_status_and_reason(self):
        report = self.make_report()

        with patch(
            "apps.reports.services.ReportUpdate.objects.create",
            side_effect=RuntimeError("history failed"),
        ):
            with self.assertRaises(RuntimeError):
                transition_report(
                    report,
                    Report.Status.REJECTED,
                    actor=self.admin,
                    rejection_reason="Duplicate report",
                )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(report.rejection_reason, "")
        self.assertEqual(ReportUpdate.objects.filter(report=report).count(), 0)

    def test_faulty_report_statuses_match_fr_08(self):
        self.assertEqual(
            FAULTY_REPORT_STATUSES,
            {
                Report.Status.VERIFIED,
                Report.Status.ASSIGNED,
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
            },
        )

    def test_reconcile_marks_water_point_faulty_for_each_qualifying_status(self):
        for index, status in enumerate(FAULTY_REPORT_STATUSES):
            with self.subTest(status=status):
                water_point = WaterPoint.objects.create(
                    name=f"Qualifying Point {index}",
                    ward=self.ward,
                    latitude=Decimal("-3.604800"),
                    longitude=Decimal("39.846200"),
                    is_active=True,
                )
                self.make_report(status=status, water_point=water_point)

                reconcile_water_point_status(water_point)

                water_point.refresh_from_db()
                self.assertEqual(water_point.status, WaterPoint.Status.FAULTY)

    def test_reconcile_treats_reported_rejected_and_closed_as_not_faulty(self):
        for index, status in enumerate(
            (
                Report.Status.REPORTED,
                Report.Status.REJECTED,
                Report.Status.CLOSED,
            )
        ):
            with self.subTest(status=status):
                water_point = WaterPoint.objects.create(
                    name=f"Inactive Point {index}",
                    ward=self.ward,
                    latitude=Decimal("-3.604800"),
                    longitude=Decimal("39.846200"),
                    status=WaterPoint.Status.FAULTY,
                    is_active=True,
                )
                self.make_report(status=status, water_point=water_point)

                reconcile_water_point_status(water_point)

                water_point.refresh_from_db()
                self.assertEqual(water_point.status, WaterPoint.Status.WORKING)

    def test_reconcile_considers_all_linked_reports_not_only_latest(self):
        self.water_point.refresh_from_db()
        self.make_report(status=Report.Status.VERIFIED)
        self.make_report(status=Report.Status.REPORTED)

        reconcile_water_point_status(self.water_point)

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_reconcile_saves_only_when_status_changes(self):
        self.water_point.refresh_from_db()
        self.make_report(status=Report.Status.REPORTED)

        with patch.object(self.water_point, "save") as save_mock:
            reconcile_water_point_status(self.water_point)
            save_mock.assert_not_called()

        self.make_report(status=Report.Status.VERIFIED)
        with patch.object(self.water_point, "save") as save_mock:
            reconcile_water_point_status(self.water_point)
            save_mock.assert_called_once_with(
                update_fields=["status", "updated_at"]
            )

        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_reconcile_rejects_unsaved_water_point(self):
        water_point = WaterPoint(
            name="Unsaved Point",
            ward=self.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
        )

        with self.assertRaises(ValidationError):
            reconcile_water_point_status(water_point)

    def test_verifying_report_marks_water_point_faulty(self):
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )

        transition_report(report, Report.Status.VERIFIED, actor=self.admin)

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_full_lifecycle_reconciles_water_point_status(self):
        self.water_point.refresh_from_db()
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )

        transition_report(report, Report.Status.VERIFIED, actor=self.admin)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        transition_report(report, Report.Status.ASSIGNED, actor=self.admin)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        self.assign(report, technician=self.technician)
        transition_report(
            report,
            Report.Status.IN_PROGRESS,
            actor=self.technician,
        )
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        transition_report(
            report,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="Replaced the pump seal.",
        )
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        transition_report(report, Report.Status.CLOSED, actor=self.admin)
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

    def test_rejecting_reported_report_does_not_mark_water_point_faulty(self):
        self.water_point.refresh_from_db()
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )

        transition_report(
            report,
            Report.Status.REJECTED,
            actor=self.admin,
            rejection_reason="Duplicate report",
        )

        report.refresh_from_db()
        self.water_point.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REJECTED)
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

    def test_rejecting_report_does_not_clear_existing_fault(self):
        self.water_point.refresh_from_db()
        qualifying_report = create_report(
            water_point=self.water_point,
            category=Report.Category.BROKEN_PUMP,
            description="Pump is broken.",
            reporter_phone="0712345678",
        )
        transition_report(
            qualifying_report,
            Report.Status.VERIFIED,
            actor=self.admin,
        )
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="Duplicate report.",
            reporter_phone="0712345678",
        )

        transition_report(
            report,
            Report.Status.REJECTED,
            actor=self.admin,
            rejection_reason="Duplicate report",
        )

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_closing_one_qualifying_report_keeps_water_point_faulty(self):
        self.water_point.refresh_from_db()
        report_one = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )
        report_two = create_report(
            water_point=self.water_point,
            category=Report.Category.BROKEN_PUMP,
            description="Pump is broken.",
            reporter_phone="0712345678",
        )

        transition_report(report_one, Report.Status.VERIFIED, actor=self.admin)
        transition_report(report_one, Report.Status.ASSIGNED, actor=self.admin)
        self.assign(report_one, technician=self.technician)
        transition_report(
            report_one,
            Report.Status.IN_PROGRESS,
            actor=self.technician,
        )
        transition_report(
            report_one,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="Replaced the pump seal.",
        )
        transition_report(report_two, Report.Status.VERIFIED, actor=self.admin)

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        transition_report(report_one, Report.Status.CLOSED, actor=self.admin)

        self.water_point.refresh_from_db()
        self.assertEqual(report_one.status, Report.Status.CLOSED)
        self.assertEqual(report_two.status, Report.Status.VERIFIED)
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

        transition_report(report_two, Report.Status.ASSIGNED, actor=self.admin)
        self.assign(report_two, technician=self.technician)
        transition_report(
            report_two,
            Report.Status.IN_PROGRESS,
            actor=self.technician,
        )
        transition_report(
            report_two,
            Report.Status.RESOLVED,
            actor=self.technician,
            note="Replaced the pump seal.",
        )
        transition_report(report_two, Report.Status.CLOSED, actor=self.admin)

        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)

    def test_reconciliation_failure_rolls_back_transition_and_history(self):
        self.water_point.refresh_from_db()
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )
        initial_update_count = ReportUpdate.objects.filter(
            report=report
        ).count()

        with patch(
            "apps.reports.services.reconcile_water_point_status",
            side_effect=RuntimeError("reconciliation failed"),
        ):
            with self.assertRaises(RuntimeError):
                transition_report(
                    report,
                    Report.Status.VERIFIED,
                    actor=self.admin,
                    note="Verified on site.",
                )

        report.refresh_from_db()
        self.water_point.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertEqual(
            ReportUpdate.objects.filter(report=report).count(),
            initial_update_count,
        )

    def test_administrator_only_transitions_reject_invalid_actors(self):
        User = get_user_model()
        unsaved_admin = User(
            username="unsaved-administrator-two",
            role=User.Role.ADMINISTRATOR,
        )
        actors = (None, AnonymousUser(), self.inactive_admin, unsaved_admin)
        cases = (
            (Report.Status.REPORTED, Report.Status.VERIFIED, {}),
            (
                Report.Status.REPORTED,
                Report.Status.REJECTED,
                {"rejection_reason": "Duplicate report"},
            ),
            (Report.Status.VERIFIED, Report.Status.ASSIGNED, {}),
            (Report.Status.RESOLVED, Report.Status.CLOSED, {}),
        )

        for actor in actors:
            for from_status, to_status, kwargs in cases:
                with self.subTest(
                    actor=actor,
                    from_status=from_status,
                    to_status=to_status,
                ):
                    report = self.make_report(status=from_status)
                    self.water_point.refresh_from_db()
                    water_point_status = self.water_point.status
                    initial_update_count = ReportUpdate.objects.filter(
                        report=report
                    ).count()

                    with self.assertRaises(ValidationError):
                        transition_report(
                            report,
                            to_status,
                            actor=actor,
                            **kwargs,
                        )

                    report.refresh_from_db()
                    self.water_point.refresh_from_db()
                    self.assertEqual(report.status, from_status)
                    self.assertEqual(report.rejection_reason, "")
                    self.assertEqual(
                        ReportUpdate.objects.filter(report=report).count(),
                        initial_update_count,
                    )
                    self.assertEqual(
                        self.water_point.status,
                        water_point_status,
                    )

    def test_technician_transitions_reject_invalid_actors(self):
        User = get_user_model()
        unsaved_technician = User(
            username="unsaved-technician",
            role=User.Role.TECHNICIAN,
        )
        inactive_technician = User.objects.create_user(
            username="inactive-technician",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
            is_active=False,
        )
        actors = (
            None,
            AnonymousUser(),
            inactive_technician,
            unsaved_technician,
        )
        cases = (
            (Report.Status.ASSIGNED, Report.Status.IN_PROGRESS, {}),
            (
                Report.Status.IN_PROGRESS,
                Report.Status.RESOLVED,
                {"note": "Replaced the pump seal."},
            ),
        )

        for actor in actors:
            for from_status, to_status, kwargs in cases:
                with self.subTest(
                    actor=actor,
                    from_status=from_status,
                    to_status=to_status,
                ):
                    report = self.make_report(status=from_status)
                    self.assign(report, technician=self.technician)
                    self.water_point.refresh_from_db()
                    water_point_status = self.water_point.status
                    initial_update_count = ReportUpdate.objects.filter(
                        report=report
                    ).count()

                    with self.assertRaises(ValidationError):
                        transition_report(
                            report,
                            to_status,
                            actor=actor,
                            **kwargs,
                        )

                    report.refresh_from_db()
                    self.water_point.refresh_from_db()
                    self.assertEqual(report.status, from_status)
                    self.assertEqual(
                        ReportUpdate.objects.filter(report=report).count(),
                        initial_update_count,
                    )
                    self.assertEqual(
                        self.water_point.status,
                        water_point_status,
                    )

    def test_history_creation_failure_rolls_back_verification_and_point(self):
        self.water_point.refresh_from_db()
        report = create_report(
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="0712345678",
        )
        self.assertEqual(report.updates.count(), 1)

        with patch(
            "apps.reports.services.ReportUpdate.objects.create",
            side_effect=RuntimeError("history failed"),
        ):
            with self.assertRaises(RuntimeError):
                transition_report(
                    report,
                    Report.Status.VERIFIED,
                    actor=self.admin,
                    note="Verified on site.",
                )

        report.refresh_from_db()
        self.water_point.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(self.water_point.status, WaterPoint.Status.WORKING)
        self.assertEqual(report.updates.count(), 1)
        self.assertEqual(
            report.updates.get().to_status,
            Report.Status.REPORTED,
        )

    def test_current_assignment_uses_id_tie_break_for_same_timestamp(self):
        report = self.make_report(status=Report.Status.ASSIGNED)
        previous = self.assign(report, technician=self.other_technician)
        current = self.assign(report, technician=self.technician)
        Assignment.objects.filter(
            pk__in=(previous.pk, current.pk)
        ).update(assigned_at=current.assigned_at)

        with self.assertRaises(ValidationError):
            transition_report(
                report,
                Report.Status.IN_PROGRESS,
                actor=self.other_technician,
            )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)

        transition_report(
            report,
            Report.Status.IN_PROGRESS,
            actor=self.technician,
        )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.IN_PROGRESS)


class ReportAssignmentServiceTests(TestCase):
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
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="assignment-service-admin",
            password="StrongPassword123!",
            role=User.Role.ADMINISTRATOR,
        )
        cls.superuser = User.objects.create_superuser(
            username="assignment-service-superuser",
            email="assignment-service-superuser@example.com",
            password="StrongPassword123!",
        )
        cls.technician = User.objects.create_user(
            username="assignment-service-technician",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
        )
        cls.other_technician = User.objects.create_user(
            username="assignment-service-other",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
        )
        cls.inactive_technician = User.objects.create_user(
            username="assignment-service-inactive-tech",
            password="StrongPassword123!",
            role=User.Role.TECHNICIAN,
            is_active=False,
        )
        cls.inactive_admin = User.objects.create_user(
            username="assignment-service-inactive-admin",
            password="StrongPassword123!",
            role=User.Role.ADMINISTRATOR,
            is_active=False,
        )

    def make_report(self, status=Report.Status.VERIFIED):
        return Report.objects.create(
            reference=f"KWP-A{Report.objects.count():07d}",
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="+254712345678",
            status=status,
        )

    def test_assigning_verified_report_creates_assignment_and_transition(self):
        report = self.make_report(status=Report.Status.VERIFIED)

        assignment = assign_report(
            report,
            self.technician,
            assigned_by=self.admin,
        )

        self.assertIsNotNone(assignment.pk)
        self.assertEqual(assignment.report, report)
        self.assertEqual(assignment.technician, self.technician)
        self.assertEqual(assignment.assigned_by, self.admin)
        self.assertIsNotNone(assignment.assigned_at)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        self.assertEqual(list(report.assignments.all()), [assignment])
        update = ReportUpdate.objects.get(report=report)
        self.assertEqual(update.from_status, Report.Status.VERIFIED)
        self.assertEqual(update.to_status, Report.Status.ASSIGNED)
        self.assertEqual(update.changed_by, self.admin)
        self.assertEqual(update.note, "")
        self.water_point.refresh_from_db()
        self.assertEqual(self.water_point.status, WaterPoint.Status.FAULTY)

    def test_superuser_can_assign_a_verified_report(self):
        report = self.make_report(status=Report.Status.VERIFIED)

        assignment = assign_report(
            report,
            self.technician,
            assigned_by=self.superuser,
        )

        self.assertEqual(assignment.assigned_by, self.superuser)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)

    def test_reassigning_assigned_report_preserves_history_without_transition(
        self,
    ):
        report = self.make_report(status=Report.Status.ASSIGNED)
        first_assignment = Assignment.objects.create(
            report=report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        initial_update_count = report.updates.count()

        second_assignment = assign_report(
            report,
            self.other_technician,
            assigned_by=self.superuser,
        )

        self.assertEqual(second_assignment.report, report)
        self.assertEqual(second_assignment.technician, self.other_technician)
        self.assertEqual(second_assignment.assigned_by, self.superuser)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.ASSIGNED)
        self.assertEqual(report.assignments.count(), 2)
        self.assertEqual(
            set(report.assignments.values_list("pk", flat=True)),
            {first_assignment.pk, second_assignment.pk},
        )
        self.assertEqual(report.updates.count(), initial_update_count)

    def test_disallowed_report_statuses_are_rejected(self):
        statuses = (
            Report.Status.REPORTED,
            Report.Status.IN_PROGRESS,
            Report.Status.RESOLVED,
            Report.Status.CLOSED,
            Report.Status.REJECTED,
        )

        for status in statuses:
            with self.subTest(status=status):
                report = self.make_report(status=status)
                initial_update_count = report.updates.count()

                with self.assertRaises(ValidationError):
                    assign_report(
                        report,
                        self.technician,
                        assigned_by=self.admin,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, status)
                self.assertEqual(report.assignments.count(), 0)
                self.assertEqual(report.updates.count(), initial_update_count)

    def test_invalid_technicians_are_rejected(self):
        User = get_user_model()
        unsaved_technician = User(
            username="assignment-service-unsaved-tech",
            role=User.Role.TECHNICIAN,
        )
        technicians = (
            None,
            AnonymousUser(),
            self.admin,
            self.superuser,
            self.inactive_technician,
            unsaved_technician,
        )

        for technician in technicians:
            with self.subTest(technician=technician):
                report = self.make_report(status=Report.Status.VERIFIED)

                with self.assertRaises(ValidationError):
                    assign_report(
                        report,
                        technician,
                        assigned_by=self.admin,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.VERIFIED)
                self.assertEqual(report.assignments.count(), 0)
                self.assertEqual(report.updates.count(), 0)

    def test_non_administrator_or_inactive_actors_are_rejected(self):
        User = get_user_model()
        unsaved_admin = User(
            username="assignment-service-unsaved-admin",
            role=User.Role.ADMINISTRATOR,
        )
        actors = (
            None,
            AnonymousUser(),
            self.technician,
            self.inactive_admin,
            unsaved_admin,
        )

        for actor in actors:
            with self.subTest(actor=actor):
                report = self.make_report(status=Report.Status.VERIFIED)

                with self.assertRaises(ValidationError):
                    assign_report(
                        report,
                        self.technician,
                        assigned_by=actor,
                    )

                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.VERIFIED)
                self.assertEqual(report.assignments.count(), 0)
                self.assertEqual(report.updates.count(), 0)

    def test_unsaved_report_is_rejected(self):
        report = Report(
            reference="KWP-ABCDEFGH",
            water_point=self.water_point,
            category=Report.Category.NO_WATER,
            description="No water since morning.",
            reporter_phone="+254712345678",
            status=Report.Status.VERIFIED,
        )

        with self.assertRaises(ValidationError):
            assign_report(
                report,
                self.technician,
                assigned_by=self.admin,
            )

        self.assertEqual(Assignment.objects.count(), 0)

    def test_transition_failure_rolls_back_assignment(self):
        report = self.make_report(status=Report.Status.VERIFIED)

        with patch(
            "apps.reports.services.transition_report",
            side_effect=RuntimeError("transition failed"),
        ):
            with self.assertRaises(RuntimeError):
                assign_report(
                    report,
                    self.technician,
                    assigned_by=self.admin,
                )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(report.assignments.count(), 0)
        self.assertEqual(report.updates.count(), 0)

    def test_assignment_creation_failure_leaves_report_unchanged(self):
        report = self.make_report(status=Report.Status.VERIFIED)

        with patch(
            "apps.reports.services.Assignment.objects.create",
            side_effect=RuntimeError("assignment failed"),
        ):
            with self.assertRaises(RuntimeError):
                assign_report(
                    report,
                    self.technician,
                    assigned_by=self.admin,
                )

        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertEqual(report.assignments.count(), 0)
        self.assertEqual(report.updates.count(), 0)
