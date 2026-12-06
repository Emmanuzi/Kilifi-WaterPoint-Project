from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class UserModelTests(TestCase):
    """Cover the custom user model, its roles and the phone number field."""

    password = "Zx9-quiet-harbor-42"

    def test_create_user_defaults_to_technician_role(self):
        user = User.objects.create_user(
            username="technician", password=self.password
        )

        self.assertEqual(user.role, User.Role.TECHNICIAN)
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser_defaults_to_administrator_role(self):
        user = User.objects.create_superuser(
            username="administrator",
            email="administrator@example.com",
            password=self.password,
        )

        self.assertEqual(user.role, User.Role.ADMINISTRATOR)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_role_field_has_expected_choices_and_default(self):
        field = User._meta.get_field("role")

        self.assertEqual(
            list(User.Role.choices),
            [
                ("administrator", "Administrator"),
                ("technician", "Technician"),
            ],
        )
        self.assertEqual(field.default, User.Role.TECHNICIAN)
        self.assertEqual(field.max_length, 20)

    def test_phone_number_is_blank_by_default_and_limited_to_20_characters(self):
        user = User.objects.create_user(username="no-phone", password=self.password)
        field = User._meta.get_field("phone_number")

        self.assertEqual(user.phone_number, "")
        self.assertEqual(field.max_length, 20)
        self.assertEqual(field.clean("", None), "")

    def test_phone_number_accepts_kenyan_formats(self):
        field = User._meta.get_field("phone_number")

        for phone in (
            "+254712345678",
            "+254112345678",
            "0712345678",
            "0112345678",
        ):
            with self.subTest(phone=phone):
                self.assertEqual(field.clean(phone, None), phone)

    def test_phone_number_rejects_other_formats(self):
        field = User._meta.get_field("phone_number")

        for phone in ("712345678", "254712345678", "+254812345678", "0812345678"):
            with self.subTest(phone=phone):
                with self.assertRaises(ValidationError):
                    field.clean(phone, None)

    def test_role_helpers(self):
        technician = User.objects.create_user(
            username="helper-technician", password=self.password
        )
        administrator = User.objects.create_user(
            username="helper-administrator",
            password=self.password,
            role=User.Role.ADMINISTRATOR,
        )
        superuser = User.objects.create_superuser(
            username="helper-superuser",
            email="superuser@example.com",
            password=self.password,
        )

        self.assertFalse(technician.is_administrator)
        self.assertTrue(technician.is_technician)
        self.assertTrue(administrator.is_administrator)
        self.assertFalse(administrator.is_technician)
        self.assertTrue(superuser.is_administrator)
        self.assertFalse(superuser.is_technician)

    def test_created_user_can_authenticate(self):
        User.objects.create_user(username="login-user", password=self.password)

        self.assertTrue(
            self.client.login(username="login-user", password=self.password)
        )


class AdminUserCreationTests(TestCase):
    """Guard the custom admin user form against Django's UserAdmin add form fields."""

    password = "Zx9-quiet-harbor-42"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password=cls.password,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_add_user_page_renders(self):
        response = self.client.get(reverse("admin:accounts_user_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "usable_password")
        self.assertContains(response, "Application role")

    def test_admin_can_create_technician_with_usable_password(self):
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "technician",
                "role": User.Role.TECHNICIAN,
                "usable_password": "true",
                "password1": self.password,
                "password2": self.password,
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="technician")
        self.assertEqual(user.role, User.Role.TECHNICIAN)
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password(self.password))

    def test_admin_can_create_user_with_unusable_password(self):
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "no-password",
                "role": User.Role.ADMINISTRATOR,
                "usable_password": "false",
                "password1": "",
                "password2": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="no-password")
        self.assertEqual(user.role, User.Role.ADMINISTRATOR)
        self.assertFalse(user.has_usable_password())
