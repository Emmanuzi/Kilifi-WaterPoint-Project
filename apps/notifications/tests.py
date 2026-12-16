from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.waterpoints.models import Ward

from .models import Advisory

User = get_user_model()


class AdvisoryModelTests(TestCase):
    """Cover the Advisory model fields, relations, ordering and permissions."""

    password = "Zx9-quiet-harbor-42"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.admin = User.objects.create_user(
            username="advisory-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="advisory-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )

    def make_advisory(self, **overrides):
        data = {
            "ward": self.ward,
            "message": "Water supply interruption in Misufini.",
            "created_by": self.admin,
        }
        data.update(overrides)
        return Advisory(**data)

    def create_advisory(self, **overrides):
        advisory = self.make_advisory(**overrides)
        advisory.save()
        return advisory

    def test_defaults_to_active(self):
        advisory = self.create_advisory()

        self.assertTrue(advisory.is_active)
        self.assertIsNotNone(advisory.created_at)
        self.assertIsNotNone(advisory.updated_at)

    def test_inactive_advisory_is_retained(self):
        advisory = self.create_advisory(is_active=False)

        self.assertFalse(advisory.is_active)
        self.assertTrue(Advisory.objects.filter(pk=advisory.pk).exists())

    def test_ward_relation(self):
        advisory = self.create_advisory()

        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(list(self.ward.advisories.all()), [advisory])

    def test_created_by_relation(self):
        advisory = self.create_advisory()

        self.assertEqual(advisory.created_by, self.admin)
        self.assertEqual(list(self.admin.advisories.all()), [advisory])

    def test_ward_with_advisories_cannot_be_deleted(self):
        self.create_advisory()

        with self.assertRaises(ProtectedError):
            self.ward.delete()

    def test_user_with_advisories_cannot_be_deleted(self):
        self.create_advisory()

        with self.assertRaises(ProtectedError):
            self.admin.delete()

    def test_default_ordering_is_newest_first(self):
        older = self.create_advisory(message="Older notice")
        newer = self.create_advisory(message="Newer notice")
        now = timezone.now()
        Advisory.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(days=1)
        )
        Advisory.objects.filter(pk=newer.pk).update(created_at=now)

        self.assertEqual(list(Advisory.objects.all()), [newer, older])

    def test_no_title_or_date_fields(self):
        field_names = {field.name for field in Advisory._meta.get_fields()}

        for field_name in ("title", "starts_on", "ends_on"):
            with self.subTest(field_name=field_name):
                self.assertNotIn(field_name, field_names)

    def test_field_configuration(self):
        ward_field = Advisory._meta.get_field("ward")
        created_by_field = Advisory._meta.get_field("created_by")
        is_active_field = Advisory._meta.get_field("is_active")
        message_field = Advisory._meta.get_field("message")

        self.assertIs(ward_field.remote_field.on_delete, models.PROTECT)
        self.assertEqual(ward_field.remote_field.related_name, "advisories")
        self.assertIs(created_by_field.remote_field.on_delete, models.PROTECT)
        self.assertEqual(created_by_field.remote_field.related_name, "advisories")
        self.assertIs(is_active_field.default, True)
        self.assertIsInstance(message_field, models.TextField)
        self.assertEqual(Advisory._meta.ordering, ["-created_at"])

    def test_str_contains_ward_and_message(self):
        advisory = self.make_advisory(
            message="Water supply interruption in Misufini."
        )

        self.assertIn("Kibarani", str(advisory))
        self.assertIn("Water supply interruption", str(advisory))

    def test_created_by_must_be_administrator_when_validated(self):
        advisory = self.make_advisory(created_by=self.technician)

        with self.assertRaises(ValidationError) as context:
            advisory.full_clean()

        self.assertIn("created_by", context.exception.message_dict)

    def test_technician_cannot_create_advisory_on_save(self):
        with self.assertRaises(ValidationError):
            Advisory.objects.create(
                ward=self.ward,
                message="Technician notice",
                created_by=self.technician,
            )

    def test_superuser_can_create_advisory(self):
        superuser = User.objects.create_superuser(
            username="advisory-superuser",
            email="advisory-superuser@example.com",
            password=self.password,
        )

        advisory = self.create_advisory(created_by=superuser)

        self.assertEqual(advisory.created_by, superuser)
