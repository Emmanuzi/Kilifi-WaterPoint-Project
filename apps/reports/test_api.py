import io
import os
import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.waterpoints.models import Ward, WaterPoint

from .models import Report, ReportUpdate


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
