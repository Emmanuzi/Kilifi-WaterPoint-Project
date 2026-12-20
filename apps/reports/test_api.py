import io
import os
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.waterpoints.models import Ward, WaterPoint

from .models import Report, ReportUpdate
from .services import TRACKING_ERROR


class ReportCreateAPITests(TestCase):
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
        cls.active_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            is_active=True,
        )
        cls.inactive_point = WaterPoint.objects.create(
            name="Old Misufini Well",
            ward=cls.ward,
            latitude=Decimal("-3.599200"),
            longitude=Decimal("39.844300"),
            is_active=False,
        )

    def setUp(self):
        self.client = APIClient()

    def payload(self, **overrides):
        data = {
            "water_point": self.active_point.pk,
            "category": Report.Category.NO_WATER,
            "description": "No water since morning.",
            "reporter_phone": "0712345678",
        }
        data.update(overrides)
        return data

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (2, 2), color="green").save(buffer, format=image_format)
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

    def test_endpoint_url_and_public_post(self):
        self.assertEqual(reverse("api-report-create"), "/api/reports/")

        response = self.client.post(
            reverse("api-report-create"),
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_creates_report_and_returns_safe_response(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(),
            format="json",
        )
        data = response.json()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(data),
            {
                "reference",
                "status",
                "category",
                "water_point",
                "created_at",
            },
        )
        self.assertRegex(data["reference"], r"^KWP-[A-HJ-NP-Z2-9]{8}$")
        self.assertEqual(data["status"], "reported")
        self.assertEqual(data["category"], "no_water")
        self.assertEqual(
            data["water_point"],
            {"id": self.active_point.pk, "name": self.active_point.name},
        )
        self.assertIsInstance(data["created_at"], str)

        raw_response = response.content.decode()
        self.assertNotIn("0712345678", raw_response)
        self.assertNotIn("+254712345678", raw_response)

        report = Report.objects.get()
        self.assertEqual(report.reference, data["reference"])
        self.assertEqual(report.reporter_phone, "+254712345678")
        self.assertEqual(report.status, Report.Status.REPORTED)
        self.assertEqual(report.water_point, self.active_point)
        updates = list(report.updates.all())
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0].from_status, "")
        self.assertEqual(updates[0].to_status, Report.Status.REPORTED)
        self.assertIsNone(updates[0].changed_by)
        self.assertEqual(updates[0].note, "")

    def test_accepts_supported_phone_formats_and_normalizes_them(self):
        cases = (
            ("0712345678", "+254712345678"),
            ("0112345678", "+254112345678"),
            ("+254712345678", "+254712345678"),
            ("+254112345678", "+254112345678"),
        )

        for raw_phone, expected in cases:
            with self.subTest(raw_phone=raw_phone):
                response = self.client.post(
                    reverse("api-report-create"),
                    self.payload(reporter_phone=raw_phone),
                    format="json",
                )
                self.assertEqual(response.status_code, 201)
                report = Report.objects.get(
                    reference=response.json()["reference"]
                )
                self.assertEqual(report.reporter_phone, expected)

    def test_accepts_optional_photo(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(photo=self.make_image()),
            format="multipart",
        )

        self.assertEqual(response.status_code, 201)
        report = Report.objects.get(reference=response.json()["reference"])
        self.assertTrue(report.photo.name.startswith("report_photos/"))
        self.assertTrue(os.path.exists(report.photo.path))
        self.assertNotIn("photo", response.json())

    def test_rejects_inactive_water_point(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(water_point=self.inactive_point.pk),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("water_point", response.json())
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_missing_or_unknown_water_point(self):
        missing = self.payload()
        missing.pop("water_point")

        response = self.client.post(
            reverse("api-report-create"),
            missing,
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("water_point", response.json())

        response = self.client.post(
            reverse("api-report-create"),
            self.payload(water_point=999999),
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("water_point", response.json())
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_invalid_category(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(category="leak"),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("category", response.json())
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_blank_description(self):
        for description in ("", "   "):
            with self.subTest(description=description):
                response = self.client.post(
                    reverse("api-report-create"),
                    self.payload(description=description),
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn("description", response.json())
                self.assertEqual(Report.objects.count(), 0)

    def test_rejects_invalid_phone(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(reporter_phone="12345"),
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("reporter_phone", response.json())
        self.assertEqual(Report.objects.count(), 0)

    def test_rejects_invalid_photo_content(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(
                photo=SimpleUploadedFile(
                    "photo.png",
                    b"not an image",
                    content_type="image/png",
                )
            ),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", response.json())
        self.assertEqual(Report.objects.count(), 0)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_rejects_disallowed_photo_format(self):
        response = self.client.post(
            reverse("api-report-create"),
            self.payload(
                photo=self.make_image(image_format="GIF", filename="photo.gif")
            ),
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", response.json())
        self.assertEqual(Report.objects.count(), 0)
        self.assertEqual(ReportUpdate.objects.count(), 0)

    def test_get_method_is_not_allowed(self):
        response = self.client.get(reverse("api-report-create"))

        self.assertEqual(response.status_code, 405)


class ReportTrackingAPITests(TestCase):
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
        cls.staff_user = User.objects.create_user(
            username="secret_staff_member",
            password="StrongPassword123!",
            role=User.Role.ADMINISTRATOR,
        )
        cls.report = Report.objects.create(
            reference="KWP-ABCDEFGH",
            water_point=cls.water_point,
            category=Report.Category.NO_WATER,
            description="Private details about the leak.",
            reporter_phone="+254712345678",
            status=Report.Status.IN_PROGRESS,
            rejection_reason="Staff-only rejection reason.",
        )
        ReportUpdate.objects.create(
            report=cls.report,
            from_status="",
            to_status=Report.Status.REPORTED,
            changed_by=None,
            note="Internal note one.",
        )
        ReportUpdate.objects.create(
            report=cls.report,
            from_status=Report.Status.REPORTED,
            to_status=Report.Status.VERIFIED,
            changed_by=cls.staff_user,
            note="Internal note two.",
        )
        ReportUpdate.objects.create(
            report=cls.report,
            from_status=Report.Status.VERIFIED,
            to_status=Report.Status.IN_PROGRESS,
            changed_by=cls.staff_user,
            note="Internal note three.",
        )

    def setUp(self):
        self.client = APIClient()
        cache.clear()

    def tearDown(self):
        cache.clear()

    def payload(self, **overrides):
        data = {
            "reference": self.report.reference,
            "reporter_phone": "0712345678",
        }
        data.update(overrides)
        return data

    def test_endpoint_url(self):
        self.assertEqual(reverse("api-report-track"), "/api/reports/track/")

    def test_public_post_returns_safe_status_and_history(self):
        response = self.client.post(
            reverse("api-report-track"),
            self.payload(),
            format="json",
        )
        data = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(data),
            {
                "reference",
                "status",
                "category",
                "water_point",
                "created_at",
                "updated_at",
                "updates",
            },
        )
        self.assertEqual(data["reference"], self.report.reference)
        self.assertEqual(data["status"], Report.Status.IN_PROGRESS)
        self.assertEqual(data["category"], Report.Category.NO_WATER)
        self.assertEqual(
            data["water_point"],
            {"id": self.water_point.pk, "name": self.water_point.name},
        )
        self.assertIsInstance(data["created_at"], str)
        self.assertIsInstance(data["updated_at"], str)
        self.assertEqual(len(data["updates"]), 3)
        for update in data["updates"]:
            self.assertEqual(
                set(update),
                {"from_status", "to_status", "created_at"},
            )
            self.assertIsInstance(update["created_at"], str)
        self.assertEqual(
            [
                (update["from_status"], update["to_status"])
                for update in data["updates"]
            ],
            [
                ("", Report.Status.REPORTED),
                (Report.Status.REPORTED, Report.Status.VERIFIED),
                (Report.Status.VERIFIED, Report.Status.IN_PROGRESS),
            ],
        )

    def test_response_never_exposes_private_or_staff_data(self):
        response = self.client.post(
            reverse("api-report-track"),
            self.payload(),
            format="json",
        )
        raw_response = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.report.reporter_phone, raw_response)
        self.assertNotIn("0712345678", raw_response)
        self.assertNotIn("reporter_phone", raw_response)
        self.assertNotIn(self.report.description, raw_response)
        self.assertNotIn("Private details", raw_response)
        self.assertNotIn(self.report.rejection_reason, raw_response)
        self.assertNotIn("rejection_reason", raw_response)
        self.assertNotIn(self.staff_user.username, raw_response)
        self.assertNotIn("changed_by", raw_response)
        self.assertNotIn("Internal note", raw_response)
        self.assertNotIn("note", raw_response)

    def test_accepts_supported_phone_formats_and_reference_variants(self):
        cases = (
            ("0712345678", "KWP-ABCDEFGH"),
            ("+254712345678", "KWP-ABCDEFGH"),
            ("0712345678", " kwp-abcdefgh "),
        )

        for phone, reference in cases:
            with self.subTest(phone=phone, reference=reference):
                cache.clear()
                response = self.client.post(
                    reverse("api-report-track"),
                    self.payload(
                        reference=reference,
                        reporter_phone=phone,
                    ),
                    format="json",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["reference"],
                    self.report.reference,
                )

    def test_failures_return_one_generic_error(self):
        invalid_payloads = (
            self.payload(reporter_phone="0700000000"),
            self.payload(reference="KWP-ABCDEFGJ"),
            self.payload(reference="not-a-reference"),
            self.payload(reference="KWP-ABCDEFG0"),
            self.payload(reporter_phone="12345"),
            self.payload(reference="", reporter_phone=""),
            {},
            self.payload(reference=[]),
            self.payload(reporter_phone=None),
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                cache.clear()
                response = self.client.post(
                    reverse("api-report-track"),
                    payload,
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"detail": TRACKING_ERROR})
                self.assertNotIn("0712345678", response.content.decode())
                self.assertNotIn(
                    self.report.description,
                    response.content.decode(),
                )

    def test_get_method_is_not_allowed(self):
        response = self.client.get(reverse("api-report-track"))

        self.assertEqual(response.status_code, 405)

    def test_endpoint_is_rate_limited(self):
        url = reverse("api-report-track")
        for _ in range(10):
            response = self.client.post(
                url,
                self.payload(),
                format="json",
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            url,
            self.payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 429)
        self.assertIn("detail", response.json())
