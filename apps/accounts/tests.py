from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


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
