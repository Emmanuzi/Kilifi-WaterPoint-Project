from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Advisory
from apps.notifications.services import (
    ADVISORY_MESSAGE_ERROR,
    ADVISORY_WARD_ERROR,
)
from apps.waterpoints.models import Ward

User = get_user_model()


class AdvisoryManagementViewTests(TestCase):
    password = "AdvisoryViewPass123!"

    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.other_ward = Ward.objects.create(name="Mtwapa")
        cls.admin = User.objects.create_user(
            username="advisory-view-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.other_admin = User.objects.create_user(
            username="advisory-view-other-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="advisory-view-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="advisory-view-superuser",
            email="advisory-view-superuser@example.com",
            password=cls.password,
            first_name="Said",
            last_name="Omar",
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

    def list_url(self):
        return reverse("admin-advisory-list")

    def create_url(self):
        return reverse("admin-advisory-create")

    def edit_url(self, advisory):
        return reverse("admin-advisory-edit", args=[advisory.pk])

    def deactivate_url(self, advisory):
        return reverse("admin-advisory-deactivate", args=[advisory.pk])

    def reactivate_url(self, advisory):
        return reverse("admin-advisory-reactivate", args=[advisory.pk])

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_advisory_url_names(self):
        advisory = self.create_advisory()

        self.assertEqual(self.list_url(), "/dashboard/advisories/")
        self.assertEqual(self.create_url(), "/dashboard/advisories/new/")
        self.assertEqual(
            self.edit_url(advisory),
            f"/dashboard/advisories/{advisory.pk}/edit/",
        )
        self.assertEqual(
            self.deactivate_url(advisory),
            f"/dashboard/advisories/{advisory.pk}/deactivate/",
        )
        self.assertEqual(
            self.reactivate_url(advisory),
            f"/dashboard/advisories/{advisory.pk}/reactivate/",
        )

    def test_anonymous_requests_redirect_to_login_with_next(self):
        advisory = self.create_advisory()
        cases = (
            ("list", "get", self.list_url(), {}),
            ("create", "get", self.create_url(), {}),
            ("edit", "get", self.edit_url(advisory), {}),
            ("deactivate", "post", self.deactivate_url(advisory), {}),
            ("reactivate", "post", self.reactivate_url(advisory), {}),
        )

        for action, method, path, data in cases:
            with self.subTest(action=action):
                response = getattr(self.client, method)(path, data)

                self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden_on_all_management_routes(self):
        advisory = self.create_advisory()
        self.client.force_login(self.technician)
        cases = (
            ("get", self.list_url(), {}),
            ("get", self.create_url(), {}),
            ("post", self.create_url(), {"ward": self.ward.pk, "message": "X"}),
            ("get", self.edit_url(advisory), {}),
            (
                "post",
                self.edit_url(advisory),
                {"ward": self.ward.pk, "message": "Changed"},
            ),
            ("post", self.deactivate_url(advisory), {}),
            ("post", self.reactivate_url(advisory), {}),
        )

        for method, path, data in cases:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, data)

                self.assertEqual(response.status_code, 403)

        advisory.refresh_from_db()
        self.assertTrue(advisory.is_active)
        self.assertEqual(
            advisory.message,
            "Water supply interruption notice 1.",
        )

    def test_administrator_and_superuser_can_access_management_pages(self):
        advisory = self.create_advisory()

        for user in (self.admin, self.superuser):
            with self.subTest(username=user.username):
                self.client.force_login(user)

                self.assertEqual(
                    self.client.get(self.list_url()).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.get(self.create_url()).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.get(self.edit_url(advisory)).status_code,
                    200,
                )

    def test_report_queue_links_to_advisory_management(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("admin-report-queue"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.list_url())
        self.assertContains(response, "Manage shortage advisories")

    def test_list_shows_all_advisories_newest_first_with_status(self):
        older = self.create_advisory(
            1,
            message="Older water interruption.",
            created_by=self.admin,
        )
        newer = self.create_advisory(
            2,
            message="Newer water interruption.\nBring containers.",
            created_by=self.superuser,
            is_active=False,
        )
        now = timezone.now()
        Advisory.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(days=1)
        )
        Advisory.objects.filter(pk=newer.pk).update(created_at=now)
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/advisory_list.html")
        self.assertContains(response, self.list_url())
        self.assertContains(response, "New advisory")
        content = response.content.decode()
        self.assertLess(
            content.index("Newer water interruption."),
            content.index("Older water interruption."),
        )
        self.assertContains(response, "Active")
        self.assertContains(response, "Inactive")
        self.assertContains(response, "advisory-status-badge--active")
        self.assertContains(response, "advisory-status-badge--inactive")
        self.assertContains(response, "Amina Juma")
        self.assertContains(response, "Said Omar")
        self.assertContains(response, self.ward.name)
        self.assertContains(response, self.edit_url(older))
        self.assertContains(response, self.edit_url(newer))
        self.assertContains(response, self.deactivate_url(older))
        self.assertNotContains(response, self.deactivate_url(newer))
        self.assertContains(response, self.reactivate_url(newer))
        self.assertNotContains(response, self.reactivate_url(older))
        self.assertContains(response, "Newer water interruption.<br>Bring containers.")
        self.assertContains(response, "<time ")

    def test_list_shows_empty_state(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No advisories have been published yet.")

    def test_list_escapes_advisory_message_html(self):
        self.create_advisory(message="<script>alert('notice')</script>")
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertContains(
            response,
            "&lt;script&gt;alert(&#x27;notice&#x27;)&lt;/script&gt;",
        )
        self.assertNotContains(response, "<script>alert('notice')</script>")

    def test_create_page_renders_ward_and_message_fields(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.create_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/advisory_form.html")
        self.assertContains(response, "New advisory")
        self.assertContains(response, 'name="ward"')
        self.assertContains(response, 'name="message"')
        self.assertContains(response, "Advisory message")
        self.assertContains(response, "Kibarani")
        self.assertContains(response, "Mtwapa")
        self.assertContains(response, "Select a ward")
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "Publish advisory")
        self.assertEqual(
            list(response.context["form"].fields["ward"].queryset),
            [self.ward, self.other_ward],
        )

    def test_administrator_can_publish_advisory(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.create_url(),
            {
                "ward": self.ward.pk,
                "message": (
                    "  Water supply interruption in Misufini.\n"
                    "Bring containers.  "
                ),
            },
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        advisory = Advisory.objects.get()
        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(
            advisory.message,
            "Water supply interruption in Misufini.\nBring containers.",
        )
        self.assertEqual(advisory.created_by, self.admin)
        self.assertTrue(advisory.is_active)
        self.assertIsNotNone(advisory.created_at)
        self.assertContains(
            response,
            "Advisory for Kibarani published.",
        )
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Water supply interruption in Misufini.")
        self.assertContains(response, "Bring containers.")

    def test_superuser_can_publish_advisory_for_another_ward(self):
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.create_url(),
            {
                "ward": self.other_ward.pk,
                "message": "Service restored in Mtwapa.",
            },
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        advisory = Advisory.objects.get()
        self.assertEqual(advisory.ward, self.other_ward)
        self.assertEqual(advisory.created_by, self.superuser)
        self.assertContains(response, "Advisory for Mtwapa published.")

    def test_create_rejects_blank_and_whitespace_messages(self):
        for message in ("", "   \n\t  "):
            with self.subTest(message=message):
                self.client.force_login(self.admin)

                response = self.client.post(
                    self.create_url(),
                    {"ward": self.ward.pk, "message": message},
                )

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/advisory_form.html",
                )
                self.assertContains(response, ADVISORY_MESSAGE_ERROR)
                self.assertIn(
                    "message",
                    response.context["form"].errors,
                )

        self.assertEqual(Advisory.objects.count(), 0)

    def test_create_rejects_missing_or_invalid_ward_and_preserves_message(
        self,
    ):
        cases = (
            ("missing", {}),
            ("invalid", {"ward": 999999}),
        )

        for label, data in cases:
            with self.subTest(case=label):
                payload = {"message": "Preserve this notice."}
                payload.update(data)
                self.client.force_login(self.admin)

                response = self.client.post(self.create_url(), payload)

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/advisory_form.html",
                )
                self.assertContains(response, ADVISORY_WARD_ERROR)
                self.assertContains(response, "Preserve this notice.")
                self.assertIn(
                    "ward",
                    response.context["form"].errors,
                )

        self.assertEqual(Advisory.objects.count(), 0)

    def test_edit_page_prefills_existing_advisory(self):
        advisory = self.create_advisory(
            message="Water interruption in Misufini.",
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.edit_url(advisory))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/advisory_form.html")
        self.assertContains(response, "Edit advisory")
        self.assertContains(response, "Water interruption in Misufini.")
        self.assertContains(response, "Save changes")
        self.assertContains(response, self.edit_url(advisory))
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_administrator_can_edit_advisory_preserving_creator(self):
        advisory = self.create_advisory(
            created_by=self.superuser,
            message="Original notice.",
        )
        original_created_at = advisory.created_at
        self.client.force_login(self.admin)

        response = self.client.post(
            self.edit_url(advisory),
            {
                "ward": self.other_ward.pk,
                "message": "  Updated notice for Misufini.  ",
            },
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        advisory.refresh_from_db()
        self.assertEqual(advisory.ward, self.other_ward)
        self.assertEqual(advisory.message, "Updated notice for Misufini.")
        self.assertEqual(advisory.created_by, self.superuser)
        self.assertEqual(advisory.created_at, original_created_at)
        self.assertTrue(advisory.is_active)
        self.assertContains(response, "Advisory for Mtwapa updated.")
        self.assertContains(response, "site-message--success")

    def test_edit_rejects_blank_message_without_changes(self):
        advisory = self.create_advisory(message="Original notice.")
        self.client.force_login(self.admin)

        response = self.client.post(
            self.edit_url(advisory),
            {"ward": self.other_ward.pk, "message": "   \n "},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/advisory_form.html")
        self.assertContains(response, ADVISORY_MESSAGE_ERROR)
        advisory.refresh_from_db()
        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(advisory.message, "Original notice.")

    def test_unknown_advisory_returns_404(self):
        self.client.force_login(self.admin)

        for method, url in (
            ("get", reverse("admin-advisory-edit", args=[999999])),
            ("post", reverse("admin-advisory-edit", args=[999999])),
            ("post", reverse("admin-advisory-deactivate", args=[999999])),
            ("post", reverse("admin-advisory-reactivate", args=[999999])),
        ):
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, {})
                self.assertEqual(response.status_code, 404)

    def test_administrator_can_deactivate_advisory_without_deleting_data(self):
        advisory = self.create_advisory(
            created_by=self.other_admin,
            message="Water interruption in Misufini.",
        )
        original_created_at = advisory.created_at
        self.client.force_login(self.admin)

        response = self.client.post(
            self.deactivate_url(advisory),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        advisory.refresh_from_db()
        self.assertFalse(advisory.is_active)
        self.assertEqual(advisory.ward, self.ward)
        self.assertEqual(
            advisory.message,
            "Water interruption in Misufini.",
        )
        self.assertEqual(advisory.created_by, self.other_admin)
        self.assertEqual(advisory.created_at, original_created_at)
        self.assertContains(response, "Advisory for Kibarani deactivated.")
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Inactive")
        self.assertContains(response, self.reactivate_url(advisory))
        self.assertNotContains(response, self.deactivate_url(advisory))

    def test_administrator_can_reactivate_inactive_advisory(self):
        advisory = self.create_advisory(
            is_active=False,
            message="Water interruption in Misufini.",
        )
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.reactivate_url(advisory),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        advisory.refresh_from_db()
        self.assertTrue(advisory.is_active)
        self.assertEqual(
            advisory.message,
            "Water interruption in Misufini.",
        )
        self.assertContains(response, "Advisory for Kibarani reactivated.")
        self.assertContains(response, "Active")
        self.assertContains(response, self.deactivate_url(advisory))
        self.assertNotContains(response, self.reactivate_url(advisory))

    def test_advisory_state_actions_are_idempotent(self):
        inactive = self.create_advisory(is_active=False)
        self.client.force_login(self.admin)

        response = self.client.post(
            self.deactivate_url(inactive),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        inactive.refresh_from_db()
        self.assertFalse(inactive.is_active)
        self.assertEqual(Advisory.objects.filter(pk=inactive.pk).count(), 1)

    def test_get_requests_to_state_actions_return_405(self):
        advisory = self.create_advisory()
        self.client.force_login(self.admin)

        for url in (
            self.deactivate_url(advisory),
            self.reactivate_url(advisory),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 405)

        advisory.refresh_from_db()
        self.assertTrue(advisory.is_active)

    def test_advisory_management_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".advisory-list", css)
        self.assertIn(".advisory-item", css)
        self.assertIn(".advisory-status-badge--active", css)
        self.assertIn(".advisory-status-badge--inactive", css)
        self.assertIn(".advisory-form", css)
