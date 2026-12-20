from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.waterpoints.models import Ward

from .models import Advisory
from .services import get_active_public_advisories

User = get_user_model()


class PublicAdvisoryTests(TestCase):
    password = "PublicAdvisoryPass123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.other_ward = Ward.objects.create(name="Mtwapa")
        cls.admin = User.objects.create_user(
            username="private-advisory-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Private",
            last_name="Creator",
            email="private-creator@example.com",
        )

    def create_advisory(self, index=1, **overrides):
        data = {
            "ward": self.ward,
            "message": f"Water supply interruption notice {index}.",
            "created_by": self.admin,
            "is_active": True,
        }
        data.update(overrides)
        return Advisory.objects.create(**data)

    def test_service_returns_only_active_kibarani_advisories(self):
        active = self.create_advisory(1)
        self.create_advisory(2, is_active=False)
        self.create_advisory(3, ward=self.other_ward, is_active=True)

        self.assertEqual(
            list(get_active_public_advisories()),
            [active],
        )

    def test_service_orders_newest_first_with_id_tie_break(self):
        first = self.create_advisory(1, message="First notice.")
        second = self.create_advisory(2, message="Second notice.")
        third = self.create_advisory(3, message="Third notice.")
        now = timezone.now()
        Advisory.objects.filter(pk=first.pk).update(
            created_at=now - timedelta(days=2)
        )
        Advisory.objects.filter(pk=second.pk).update(created_at=now)
        Advisory.objects.filter(pk=third.pk).update(created_at=now)

        self.assertEqual(
            list(get_active_public_advisories()),
            [third, second, first],
        )

    def test_home_is_public_and_shows_active_kibarani_advisory(self):
        advisory = self.create_advisory(
            1,
            message="Water supply interruption in Misufini.",
        )

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")
        self.assertContains(response, "Advisories for Kibarani Ward")
        self.assertContains(response, "Water supply interruption in Misufini.")
        self.assertContains(response, "Published")
        self.assertContains(response, "<time datetime=")
        self.assertEqual(
            list(response.context["advisories"]),
            [advisory],
        )
        self.assertNotContains(response, "No active advisories")

    def test_home_hides_inactive_and_other_ward_advisories(self):
        self.create_advisory(
            1,
            message="Inactive Kibarani advisory.",
            is_active=False,
        )
        self.create_advisory(
            2,
            message="Active Mtwapa advisory.",
            ward=self.other_ward,
        )

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Inactive Kibarani advisory.")
        self.assertNotContains(response, "Active Mtwapa advisory.")
        self.assertEqual(list(response.context["advisories"]), [])
        self.assertContains(
            response,
            "No active advisories for Kibarani Ward right now.",
        )

    def test_home_shows_empty_state_when_no_advisories_exist(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Advisories for Kibarani Ward")
        self.assertContains(
            response,
            "No active advisories for Kibarani Ward right now.",
        )
        self.assertNotContains(response, "home-advisory-list")

    def test_home_orders_active_advisories_newest_first(self):
        older = self.create_advisory(1, message="Older public notice.")
        newer = self.create_advisory(2, message="Newer public notice.")
        now = timezone.now()
        Advisory.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(days=1)
        )
        Advisory.objects.filter(pk=newer.pk).update(created_at=now)

        response = self.client.get(reverse("home"))

        content = response.content.decode()
        self.assertLess(
            content.index("Newer public notice."),
            content.index("Older public notice."),
        )

    def test_home_escapes_advisory_html_and_preserves_line_breaks(self):
        self.create_advisory(
            1,
            message=(
                "<script>alert('notice') & more</script>\n"
                "Second line."
            ),
        )

        response = self.client.get(reverse("home"))

        self.assertNotContains(
            response,
            "<script>alert('notice') & more</script>",
        )
        self.assertContains(
            response,
            "&lt;script&gt;alert(&#x27;notice&#x27;) &amp; more"
            "&lt;/script&gt;<br>Second line.",
        )

    def test_home_omits_creator_details_and_management_controls(self):
        self.create_advisory(1)

        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "Private Creator")
        self.assertNotContains(response, self.admin.username)
        self.assertNotContains(response, self.admin.email)
        self.assertNotContains(response, "/dashboard/advisories/")
        self.assertNotContains(response, "New advisory")
        self.assertNotContains(response, "Deactivate advisory")
        self.assertNotContains(response, "csrfmiddlewaretoken")
        self.assertNotContains(response, "site-message")

    def test_home_advisory_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".home-advisories", css)
        self.assertIn(".home-advisory-list", css)
        self.assertIn(".home-advisory", css)
        self.assertIn(".home-advisory__message", css)
        self.assertIn(".home-advisory__meta", css)
        self.assertIn(".home-advisories__empty", css)
