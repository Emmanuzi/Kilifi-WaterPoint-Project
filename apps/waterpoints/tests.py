import io
import os
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings
from PIL import Image

from .models import Ward, WaterPoint


class WardModelTests(TestCase):
    """Cover the Ward model fields, constraints and ordering."""

    @classmethod
    def setUpTestData(cls):
        cls.kibarani = Ward.objects.create(name="Kibarani")

    def test_str_returns_name(self):
        self.assertEqual(str(self.kibarani), "Kibarani")

    def test_name_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ward.objects.create(name="Kibarani")

    def test_name_longer_than_100_characters_fails_full_clean(self):
        ward = Ward(name="W" * 101)

        with self.assertRaises(ValidationError) as context:
            ward.full_clean()

        self.assertIn("name", context.exception.message_dict)

    def test_default_ordering_is_by_name(self):
        Ward.objects.create(name="Mtwapa")
        Ward.objects.create(name="Misufini")

        names = list(Ward.objects.values_list("name", flat=True))

        self.assertEqual(names, ["Kibarani", "Misufini", "Mtwapa"])

    def test_name_field_configuration(self):
        field = Ward._meta.get_field("name")

        self.assertEqual(field.max_length, 100)
        self.assertTrue(field.unique)
        self.assertEqual(Ward._meta.ordering, ["name"])


class WaterPointModelTests(TestCase):
    """Cover the WaterPoint model fields, validation and constraints."""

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

    def make_water_point(self, **overrides):
        data = {
            "name": "Misufini Borehole",
            "ward": self.ward,
            "latitude": Decimal("-3.600000"),
            "longitude": Decimal("39.800000"),
        }
        data.update(overrides)
        return WaterPoint(**data)

    def create_water_point(self, **overrides):
        water_point = self.make_water_point(**overrides)
        water_point.save()
        return water_point

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (2, 2), color="blue").save(buffer, format=image_format)
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

    def test_defaults(self):
        water_point = self.create_water_point()

        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)
        self.assertTrue(water_point.is_active)
        self.assertEqual(water_point.photo.name, "")
        self.assertIsNotNone(water_point.created_at)
        self.assertIsNotNone(water_point.updated_at)

    def test_status_field_configuration(self):
        field = WaterPoint._meta.get_field("status")

        self.assertEqual(
            list(WaterPoint.Status.choices),
            [("working", "Working"), ("faulty", "Faulty")],
        )
        self.assertEqual(field.max_length, 20)
        self.assertEqual(field.default, WaterPoint.Status.WORKING)

    def test_str_returns_name(self):
        water_point = self.make_water_point(name="Misufini Borehole")

        self.assertEqual(str(water_point), "Misufini Borehole")

    def test_default_ordering_is_by_name(self):
        self.create_water_point(name="Zebra Point")
        self.create_water_point(name="Alpha Point")

        names = list(WaterPoint.objects.values_list("name", flat=True))

        self.assertEqual(names, ["Alpha Point", "Zebra Point"])

    def test_ward_relation(self):
        water_point = self.create_water_point()

        self.assertEqual(water_point.ward, self.ward)
        self.assertEqual(list(self.ward.water_points.all()), [water_point])

    def test_ward_is_required(self):
        water_point = self.make_water_point(ward=None)

        with self.assertRaises(ValidationError) as context:
            water_point.full_clean()

        self.assertIn("ward", context.exception.message_dict)

    def test_ward_with_water_points_cannot_be_deleted(self):
        self.create_water_point()

        with self.assertRaises(ProtectedError):
            self.ward.delete()

    def test_name_longer_than_150_characters_fails_full_clean(self):
        water_point = self.make_water_point(name="W" * 151)

        with self.assertRaises(ValidationError) as context:
            water_point.full_clean()

        self.assertIn("name", context.exception.message_dict)

    def test_boundary_coordinates_pass_full_clean(self):
        for latitude, longitude in (
            (Decimal("-90"), Decimal("-180")),
            (Decimal("90"), Decimal("180")),
        ):
            with self.subTest(latitude=latitude, longitude=longitude):
                self.make_water_point(
                    latitude=latitude, longitude=longitude
                ).full_clean()

    def test_out_of_range_coordinates_fail_full_clean(self):
        for field, value in (
            ("latitude", Decimal("90.000001")),
            ("latitude", Decimal("-90.000001")),
            ("longitude", Decimal("180.000001")),
            ("longitude", Decimal("-180.000001")),
        ):
            with self.subTest(field=field, value=value):
                water_point = self.make_water_point(**{field: value})

                with self.assertRaises(ValidationError) as context:
                    water_point.full_clean()

                self.assertIn(field, context.exception.message_dict)

    def test_database_rejects_out_of_range_coordinates(self):
        for field, value in (
            ("latitude", Decimal("91.000000")),
            ("longitude", Decimal("181.000000")),
        ):
            with self.subTest(field=field, value=value):
                data = {
                    "name": "Out of range",
                    "ward": self.ward,
                    "latitude": Decimal("-3.600000"),
                    "longitude": Decimal("39.800000"),
                }
                data[field] = value

                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        WaterPoint.objects.create(**data)

    def test_is_active_can_be_deactivated(self):
        water_point = self.create_water_point(is_active=False)

        self.assertFalse(water_point.is_active)
        self.assertTrue(WaterPoint.objects.filter(pk=water_point.pk).exists())

    def test_photo_is_optional(self):
        self.make_water_point().full_clean()

    def test_photo_accepts_valid_image(self):
        water_point = self.make_water_point(photo=self.make_image())

        water_point.full_clean()
        water_point.save()

        self.assertTrue(water_point.photo.name.startswith("water_point_photos/"))
        self.assertTrue(os.path.exists(water_point.photo.path))

    def test_photo_rejects_content_that_is_not_an_image(self):
        water_point = self.make_water_point(
            photo=SimpleUploadedFile(
                "photo.png",
                b"not an image",
                content_type="image/png",
            )
        )

        with self.assertRaises(ValidationError) as context:
            water_point.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_disallowed_image_format(self):
        water_point = self.make_water_point(
            photo=self.make_image(image_format="GIF", filename="photo.gif")
        )

        with self.assertRaises(ValidationError) as context:
            water_point.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_oversized_file(self):
        with patch("apps.waterpoints.validators.MAX_PHOTO_SIZE", 10):
            water_point = self.make_water_point(photo=self.make_image())

            with self.assertRaises(ValidationError) as context:
                water_point.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_rejects_images_with_too_many_pixels(self):
        with patch("apps.waterpoints.validators.MAX_IMAGE_PIXELS", 1):
            water_point = self.make_water_point(photo=self.make_image())

            with self.assertRaises(ValidationError) as context:
                water_point.full_clean()

        self.assertIn("photo", context.exception.message_dict)

    def test_photo_field_configuration(self):
        field = WaterPoint._meta.get_field("photo")

        self.assertEqual(field.upload_to, "water_point_photos/%Y/%m/")
        self.assertEqual(field.max_length, 255)
        self.assertTrue(field.blank)

    def test_index_and_check_constraints_are_defined(self):
        self.assertEqual(WaterPoint._meta.ordering, ["name"])
        self.assertIn(
            ["ward", "status"],
            [index.fields for index in WaterPoint._meta.indexes],
        )
        self.assertEqual(
            {constraint.name for constraint in WaterPoint._meta.constraints},
            {
                "waterpoint_latitude_range",
                "waterpoint_longitude_range",
            },
        )
