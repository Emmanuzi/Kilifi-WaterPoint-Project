import io
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from .models import Ward, WaterPoint
from .services import (
    PHOTO_UNCHANGED,
    WATERPOINT_ACTOR_ERROR,
    WATERPOINT_NAME_ERROR,
    WATERPOINT_STATE_ERROR,
    WATERPOINT_WARD_ERROR,
    create_water_point,
    set_water_point_active,
    update_water_point,
)

User = get_user_model()


class WaterPointManagementServiceTests(TestCase):
    password = "WaterPointServicePass123!"

    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp()
        cls._override_media_root = override_settings(
            MEDIA_ROOT=cls._media_root
        )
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
        cls.other_ward = Ward.objects.create(name="Mtwapa")
        cls.admin = User.objects.create_user(
            username="wp-service-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.other_admin = User.objects.create_user(
            username="wp-service-other-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="wp-service-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.inactive_admin = User.objects.create_user(
            username="wp-service-inactive-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            is_active=False,
        )
        cls.superuser = User.objects.create_superuser(
            username="wp-service-superuser",
            email="wp-service-superuser@example.com",
            password=cls.password,
        )

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(
            buffer,
            format=image_format,
        )
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

    def make_water_point(self, **overrides):
        data = {
            "name": "Misufini Borehole",
            "ward": self.ward,
            "latitude": Decimal("-3.604800"),
            "longitude": Decimal("39.846200"),
        }
        data.update(overrides)
        return WaterPoint.objects.create(**data)

    def create_point(self, **overrides):
        data = {
            "name": "  Misufini Borehole  ",
            "ward": self.ward,
            "latitude": Decimal("-3.604800"),
            "longitude": Decimal("39.846200"),
            "is_active": True,
            "photo": None,
            "actor": self.admin,
        }
        data.update(overrides)
        return create_water_point(**data)

    def test_create_water_point_trims_name_and_sets_working_status(self):
        water_point = self.create_point(
            is_active=False,
        )

        self.assertEqual(water_point.name, "Misufini Borehole")
        self.assertEqual(water_point.ward, self.ward)
        self.assertEqual(water_point.latitude, Decimal("-3.604800"))
        self.assertEqual(water_point.longitude, Decimal("39.846200"))
        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)
        self.assertFalse(water_point.is_active)
        self.assertTrue(WaterPoint.objects.filter(pk=water_point.pk).exists())

    def test_superuser_can_create_water_point(self):
        water_point = self.create_point(actor=self.superuser)

        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)
        self.assertTrue(water_point.is_active)

    def test_create_water_point_stores_valid_photo(self):
        water_point = self.create_point(photo=self.make_image())

        self.assertTrue(
            water_point.photo.name.startswith("water_point_photos/")
        )

    def test_create_water_point_rejects_invalid_photo_content(self):
        with self.assertRaises(ValidationError) as context:
            self.create_point(
                photo=SimpleUploadedFile(
                    "photo.png",
                    b"not an image",
                    content_type="image/png",
                )
            )

        self.assertIn("photo", context.exception.message_dict)
        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_create_water_point_rejects_oversized_photo(self):
        with patch("apps.waterpoints.validators.MAX_PHOTO_SIZE", 10):
            with self.assertRaises(ValidationError) as context:
                self.create_point(photo=self.make_image())

        self.assertIn("photo", context.exception.message_dict)
        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_create_water_point_rejects_non_administrator_actors(self):
        actors = (
            self.technician,
            self.inactive_admin,
            AnonymousUser(),
            None,
        )

        for actor in actors:
            with self.subTest(actor=actor):
                with self.assertRaisesMessage(
                    ValidationError,
                    WATERPOINT_ACTOR_ERROR,
                ):
                    self.create_point(actor=actor)

        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_create_water_point_rejects_invalid_name_ward_and_coordinates(
        self,
    ):
        with self.assertRaises(ValidationError) as name_context:
            self.create_point(name="   ")
        self.assertEqual(
            name_context.exception.message_dict["name"],
            [WATERPOINT_NAME_ERROR],
        )

        for ward in (None, Ward(name="Unsaved")):
            with self.subTest(ward=ward):
                with self.assertRaises(ValidationError) as ward_context:
                    self.create_point(ward=ward)
                self.assertEqual(
                    ward_context.exception.message_dict["ward"],
                    [WATERPOINT_WARD_ERROR],
                )

        invalid_coordinates = (
            {"latitude": Decimal("90.000001")},
            {"latitude": Decimal("-90.000001")},
            {"longitude": Decimal("180.000001")},
            {"longitude": Decimal("-180.000001")},
        )
        for coordinates in invalid_coordinates:
            with self.subTest(coordinates=coordinates):
                with self.assertRaises(ValidationError) as context:
                    self.create_point(**coordinates)
                field = next(iter(coordinates))
                self.assertIn(field, context.exception.message_dict)

        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_update_preserves_derived_status_and_existing_photo(self):
        water_point = self.make_water_point(
            status=WaterPoint.Status.FAULTY,
        )
        water_point.photo = self.make_image()
        water_point.save()
        original_photo_name = water_point.photo.name

        updated = update_water_point(
            water_point,
            name="  Renamed Borehole  ",
            ward=self.other_ward,
            latitude=Decimal("-3.610000"),
            longitude=Decimal("39.850000"),
            is_active=False,
            actor=self.other_admin,
        )

        updated.refresh_from_db()
        self.assertEqual(updated.name, "Renamed Borehole")
        self.assertEqual(updated.ward, self.other_ward)
        self.assertEqual(updated.latitude, Decimal("-3.610000"))
        self.assertEqual(updated.longitude, Decimal("39.850000"))
        self.assertFalse(updated.is_active)
        self.assertEqual(updated.status, WaterPoint.Status.FAULTY)
        self.assertEqual(updated.photo.name, original_photo_name)

    def test_update_can_replace_and_clear_photo(self):
        water_point = self.make_water_point(photo=self.make_image())
        old_photo_name = water_point.photo.name
        replacement = self.make_image(filename="new-photo.png")

        updated = update_water_point(
            water_point,
            name=water_point.name,
            ward=water_point.ward,
            latitude=water_point.latitude,
            longitude=water_point.longitude,
            is_active=True,
            photo=replacement,
            actor=self.admin,
        )

        updated.refresh_from_db()
        self.assertNotEqual(updated.photo.name, old_photo_name)
        self.assertTrue(
            updated.photo.name.startswith("water_point_photos/")
        )

        cleared = update_water_point(
            updated,
            name=updated.name,
            ward=updated.ward,
            latitude=updated.latitude,
            longitude=updated.longitude,
            is_active=True,
            photo=None,
            actor=self.admin,
        )

        cleared.refresh_from_db()
        self.assertFalse(bool(cleared.photo))

    def test_update_rejects_invalid_actor_fields_and_state(self):
        water_point = self.make_water_point()

        with self.assertRaisesMessage(ValidationError, WATERPOINT_ACTOR_ERROR):
            update_water_point(
                water_point,
                name="Changed",
                ward=self.ward,
                latitude=water_point.latitude,
                longitude=water_point.longitude,
                is_active=True,
                actor=self.technician,
            )

        with self.assertRaises(ValidationError) as name_context:
            update_water_point(
                water_point,
                name="  ",
                ward=self.ward,
                latitude=water_point.latitude,
                longitude=water_point.longitude,
                is_active=True,
                actor=self.admin,
            )
        self.assertIn("name", name_context.exception.message_dict)

        with self.assertRaises(ValidationError) as coordinate_context:
            update_water_point(
                water_point,
                name="Changed",
                ward=self.ward,
                latitude=Decimal("91"),
                longitude=water_point.longitude,
                is_active=True,
                actor=self.admin,
            )
        self.assertIn("latitude", coordinate_context.exception.message_dict)

        with self.assertRaisesMessage(ValidationError, WATERPOINT_STATE_ERROR):
            update_water_point(
                WaterPoint(
                    name="Unsaved",
                    ward=self.ward,
                    latitude=Decimal("-3.600000"),
                    longitude=Decimal("39.800000"),
                ),
                name="Changed",
                ward=self.ward,
                latitude=Decimal("-3.600000"),
                longitude=Decimal("39.800000"),
                is_active=True,
                actor=self.admin,
            )

        water_point.refresh_from_db()
        self.assertEqual(water_point.name, "Misufini Borehole")
        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)

    def test_update_photo_sentinel_preserves_existing_photo(self):
        water_point = self.make_water_point(photo=self.make_image())
        original_photo_name = water_point.photo.name

        update_water_point(
            water_point,
            name="Renamed Borehole",
            ward=water_point.ward,
            latitude=water_point.latitude,
            longitude=water_point.longitude,
            is_active=True,
            photo=PHOTO_UNCHANGED,
            actor=self.admin,
        )

        water_point.refresh_from_db()
        self.assertEqual(water_point.photo.name, original_photo_name)
        self.assertEqual(water_point.name, "Renamed Borehole")

    def test_set_water_point_active_toggles_only_flag_and_is_idempotent(self):
        water_point = self.make_water_point(
            status=WaterPoint.Status.FAULTY,
            photo=self.make_image(),
        )

        deactivated = set_water_point_active(
            water_point,
            is_active=False,
            actor=self.admin,
        )
        deactivated.refresh_from_db()

        self.assertFalse(deactivated.is_active)
        self.assertEqual(deactivated.status, WaterPoint.Status.FAULTY)
        self.assertEqual(deactivated.name, "Misufini Borehole")
        self.assertTrue(bool(deactivated.photo))

        set_water_point_active(
            deactivated,
            is_active=False,
            actor=self.other_admin,
        )
        deactivated.refresh_from_db()
        self.assertFalse(deactivated.is_active)

        reactivated = set_water_point_active(
            deactivated,
            is_active=True,
            actor=self.superuser,
        )
        reactivated.refresh_from_db()

        self.assertTrue(reactivated.is_active)
        self.assertEqual(reactivated.status, WaterPoint.Status.FAULTY)
        self.assertEqual(WaterPoint.objects.count(), 1)

    def test_set_water_point_active_rejects_invalid_actor_and_state(self):
        water_point = self.make_water_point()

        with self.assertRaisesMessage(ValidationError, WATERPOINT_ACTOR_ERROR):
            set_water_point_active(
                water_point,
                is_active=False,
                actor=self.technician,
            )
        with self.assertRaisesMessage(ValidationError, WATERPOINT_STATE_ERROR):
            set_water_point_active(
                WaterPoint(
                    name="Unsaved",
                    ward=self.ward,
                    latitude=Decimal("-3.600000"),
                    longitude=Decimal("39.800000"),
                ),
                is_active=False,
                actor=self.admin,
            )

        water_point.refresh_from_db()
        self.assertTrue(water_point.is_active)
