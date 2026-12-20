from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.waterpoints.models import Ward

from .models import Advisory
from .services import (
    ADVISORY_ACTOR_ERROR,
    ADVISORY_MESSAGE_ERROR,
    ADVISORY_STATE_ERROR,
    ADVISORY_WARD_ERROR,
    create_advisory,
    set_advisory_active,
    update_advisory,
)

User = get_user_model()


class AdvisoryServiceTests(TestCase):
    password = "AdvisoryPass123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.other_ward = Ward.objects.create(name="Mtwapa")
        cls.admin = User.objects.create_user(
            username="service-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.other_admin = User.objects.create_user(
            username="service-other-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="service-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.inactive_admin = User.objects.create_user(
            username="service-inactive-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            is_active=False,
        )
        cls.superuser = User.objects.create_superuser(
            username="service-superuser",
            email="service-superuser@example.com",
            password=cls.password,
        )

    def make_advisory(self, **overrides):
        is_active = overrides.pop("is_active", True)
        data = {
            "ward": self.ward,
            "message": "Water supply interruption in Misufini.",
            "created_by": self.admin,
        }
        data.update(overrides)
        advisory = create_advisory(**data)
        if not is_active:
            set_advisory_active(advisory, is_active=False, actor=self.admin)
        return advisory

    def test_create_advisory_trims_message_and_sets_defaults(self):
        advisory = self.make_advisory(
            message="  Water supply interruption in Misufini.  \n",
        )

        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(
            advisory.message,
            "Water supply interruption in Misufini.",
        )
        self.assertEqual(advisory.created_by, self.admin)
        self.assertTrue(advisory.is_active)
        self.assertIsNotNone(advisory.created_at)
        self.assertIsNotNone(advisory.updated_at)

    def test_superuser_can_create_advisory(self):
        advisory = self.make_advisory(created_by=self.superuser)

        self.assertEqual(advisory.created_by, self.superuser)
        self.assertTrue(advisory.is_active)

    def test_create_advisory_rejects_non_administrator_actors(self):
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
                    ADVISORY_ACTOR_ERROR,
                ):
                    create_advisory(
                        ward=self.ward,
                        message="Water interruption.",
                        created_by=actor,
                    )

        self.assertEqual(Advisory.objects.count(), 0)

    def test_create_advisory_rejects_blank_message(self):
        for message in ("", "   \n\t  ", None):
            with self.subTest(message=message):
                with self.assertRaises(ValidationError) as context:
                    create_advisory(
                        ward=self.ward,
                        message=message,
                        created_by=self.admin,
                    )

                self.assertIn("message", context.exception.message_dict)
                self.assertEqual(
                    context.exception.message_dict["message"],
                    [ADVISORY_MESSAGE_ERROR],
                )

        self.assertEqual(Advisory.objects.count(), 0)

    def test_create_advisory_rejects_missing_or_unsaved_ward(self):
        wards = (None, Ward(name="Unsaved"))

        for ward in wards:
            with self.subTest(ward=ward):
                with self.assertRaises(ValidationError) as context:
                    create_advisory(
                        ward=ward,
                        message="Water interruption.",
                        created_by=self.admin,
                    )

                self.assertEqual(
                    context.exception.message_dict["ward"],
                    [ADVISORY_WARD_ERROR],
                )

        self.assertEqual(Advisory.objects.count(), 0)

    def test_update_advisory_preserves_creator_and_creation_time(self):
        advisory = self.make_advisory()
        original_created_at = advisory.created_at

        updated = update_advisory(
            advisory,
            ward=self.other_ward,
            message="  Service restored in Misufini.  ",
            actor=self.other_admin,
        )

        updated.refresh_from_db()
        self.assertEqual(updated.pk, advisory.pk)
        self.assertEqual(updated.ward, self.other_ward)
        self.assertEqual(updated.message, "Service restored in Misufini.")
        self.assertEqual(updated.created_by, self.admin)
        self.assertEqual(updated.created_at, original_created_at)
        self.assertTrue(updated.is_active)

    def test_update_advisory_rejects_invalid_actor_message_ward_and_state(
        self,
    ):
        advisory = self.make_advisory()

        with self.assertRaisesMessage(ValidationError, ADVISORY_ACTOR_ERROR):
            update_advisory(
                advisory,
                ward=self.other_ward,
                message="Updated.",
                actor=self.technician,
            )
        with self.assertRaises(ValidationError) as message_context:
            update_advisory(
                advisory,
                ward=self.other_ward,
                message="   ",
                actor=self.admin,
            )
        self.assertIn("message", message_context.exception.message_dict)
        with self.assertRaises(ValidationError) as ward_context:
            update_advisory(
                advisory,
                ward=None,
                message="Updated.",
                actor=self.admin,
            )
        self.assertIn("ward", ward_context.exception.message_dict)
        with self.assertRaisesMessage(ValidationError, ADVISORY_STATE_ERROR):
            update_advisory(
                Advisory(
                    ward=self.ward,
                    message="Unsaved.",
                    created_by=self.admin,
                ),
                ward=self.ward,
                message="Updated.",
                actor=self.admin,
            )

        advisory.refresh_from_db()
        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(
            advisory.message,
            "Water supply interruption in Misufini.",
        )
        self.assertTrue(advisory.is_active)

    def test_set_advisory_active_toggles_flag_and_preserves_content(self):
        advisory = self.make_advisory()
        original_created_at = advisory.created_at

        deactivated = set_advisory_active(
            advisory,
            is_active=False,
            actor=self.admin,
        )
        deactivated.refresh_from_db()

        self.assertFalse(deactivated.is_active)
        self.assertEqual(deactivated.ward, self.ward)
        self.assertEqual(
            deactivated.message,
            "Water supply interruption in Misufini.",
        )
        self.assertEqual(deactivated.created_by, self.admin)
        self.assertEqual(deactivated.created_at, original_created_at)

        reactivated = set_advisory_active(
            deactivated,
            is_active=True,
            actor=self.other_admin,
        )
        reactivated.refresh_from_db()

        self.assertTrue(reactivated.is_active)
        self.assertEqual(reactivated.ward, self.ward)
        self.assertEqual(
            reactivated.message,
            "Water supply interruption in Misufini.",
        )
        self.assertEqual(reactivated.created_by, self.admin)
        self.assertEqual(reactivated.created_at, original_created_at)

    def test_set_advisory_active_is_idempotent(self):
        advisory = self.make_advisory(is_active=False)

        set_advisory_active(advisory, is_active=False, actor=self.admin)
        advisory.refresh_from_db()

        self.assertFalse(advisory.is_active)
        self.assertEqual(Advisory.objects.count(), 1)

    def test_set_advisory_active_rejects_invalid_actor_and_state(self):
        advisory = self.make_advisory()

        with self.assertRaisesMessage(ValidationError, ADVISORY_ACTOR_ERROR):
            set_advisory_active(
                advisory,
                is_active=False,
                actor=self.technician,
            )
        with self.assertRaisesMessage(ValidationError, ADVISORY_STATE_ERROR):
            set_advisory_active(
                Advisory(
                    ward=self.ward,
                    message="Unsaved.",
                    created_by=self.admin,
                ),
                is_active=False,
                actor=self.admin,
            )

        advisory.refresh_from_db()
        self.assertTrue(advisory.is_active)
