from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import Ward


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
