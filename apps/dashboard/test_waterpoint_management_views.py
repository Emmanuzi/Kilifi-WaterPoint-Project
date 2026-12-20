import io
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.reports.models import Assignment, Report, ReportUpdate
from apps.waterpoints.models import Ward, WaterPoint
from apps.waterpoints.services import (
    WATERPOINT_NAME_ERROR,
    WATERPOINT_WARD_ERROR,
)

User = get_user_model()


class WaterPointManagementViewTests(TestCase):
    password = "WaterPointViewPass123!"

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
            username="wp-view-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="wp-view-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="wp-view-superuser",
            email="wp-view-superuser@example.com",
            password=cls.password,
        )

    def make_image(self, image_format="PNG", filename="photo.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="green").save(
            buffer,
            format=image_format,
        )
        return SimpleUploadedFile(
            filename,
            buffer.getvalue(),
            content_type=f"image/{image_format.lower()}",
        )

    def create_water_point(self, **overrides):
        data = {
            "name": "Misufini Borehole",
            "ward": self.ward,
            "latitude": Decimal("-3.604800"),
            "longitude": Decimal("39.846200"),
            "status": WaterPoint.Status.WORKING,
            "is_active": True,
        }
        data.update(overrides)
        return WaterPoint.objects.create(**data)

    def valid_form_data(self, **overrides):
        data = {
            "name": "Misufini Borehole",
            "ward": self.ward.pk,
            "latitude": "-3.604800",
            "longitude": "39.846200",
            "is_active": "on",
        }
        data.update(overrides)
        return data

    def list_url(self):
        return reverse("admin-waterpoint-list")

    def create_url(self):
        return reverse("admin-waterpoint-create")

    def edit_url(self, water_point):
        return reverse("admin-waterpoint-edit", args=[water_point.pk])

    def deactivate_url(self, water_point):
        return reverse(
            "admin-waterpoint-deactivate",
            args=[water_point.pk],
        )

    def reactivate_url(self, water_point):
        return reverse(
            "admin-waterpoint-reactivate",
            args=[water_point.pk],
        )

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(parse_qs(parsed.query), {"next": [original_path]})

    def test_waterpoint_management_url_names(self):
        water_point = self.create_water_point()

        self.assertEqual(self.list_url(), "/dashboard/water-points/")
        self.assertEqual(
            self.create_url(),
            "/dashboard/water-points/new/",
        )
        self.assertEqual(
            self.edit_url(water_point),
            f"/dashboard/water-points/{water_point.pk}/edit/",
        )
        self.assertEqual(
            self.deactivate_url(water_point),
            f"/dashboard/water-points/{water_point.pk}/deactivate/",
        )
        self.assertEqual(
            self.reactivate_url(water_point),
            f"/dashboard/water-points/{water_point.pk}/reactivate/",
        )

    def test_anonymous_requests_redirect_to_login_with_next(self):
        water_point = self.create_water_point()
        cases = (
            ("get", self.list_url(), {}),
            ("get", self.create_url(), {}),
            ("post", self.create_url(), self.valid_form_data()),
            ("get", self.edit_url(water_point), {}),
            ("post", self.edit_url(water_point), self.valid_form_data()),
            ("post", self.deactivate_url(water_point), {}),
            ("post", self.reactivate_url(water_point), {}),
        )

        for method, path, data in cases:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, data)

                self.assert_redirects_to_login(response, path)

    def test_technician_is_forbidden_on_all_management_routes(self):
        water_point = self.create_water_point()
        self.client.force_login(self.technician)
        cases = (
            ("get", self.list_url(), {}),
            ("get", self.create_url(), {}),
            ("post", self.create_url(), self.valid_form_data()),
            ("get", self.edit_url(water_point), {}),
            ("post", self.edit_url(water_point), self.valid_form_data()),
            ("post", self.deactivate_url(water_point), {}),
            ("post", self.reactivate_url(water_point), {}),
        )

        for method, path, data in cases:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, data)

                self.assertEqual(response.status_code, 403)

        water_point.refresh_from_db()
        self.assertTrue(water_point.is_active)
        self.assertEqual(water_point.name, "Misufini Borehole")
        self.assertEqual(WaterPoint.objects.count(), 1)

    def test_administrator_and_superuser_can_access_management_pages(self):
        water_point = self.create_water_point()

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
                    self.client.get(self.edit_url(water_point)).status_code,
                    200,
                )

    def test_report_queue_links_to_waterpoint_management(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("admin-report-queue"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.list_url())
        self.assertContains(response, "Manage water points")

    def test_list_shows_all_water_points_ordered_with_status_and_actions(self):
        zebra = self.create_water_point(
            name="Zebra Point",
            is_active=False,
            status=WaterPoint.Status.FAULTY,
            photo="water_point_photos/2026/12/demo.png",
        )
        alpha = self.create_water_point(
            name="Alpha Point",
            ward=self.other_ward,
            status=WaterPoint.Status.WORKING,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "dashboard/waterpoint_list.html",
        )
        self.assertContains(response, "New water point")
        content = response.content.decode()
        self.assertLess(
            content.index("Alpha Point"),
            content.index("Zebra Point"),
        )
        self.assertContains(response, "Active")
        self.assertContains(response, "Inactive")
        self.assertContains(response, "Working")
        self.assertContains(response, "Faulty")
        self.assertContains(response, "status-badge--working")
        self.assertContains(response, "status-badge--faulty")
        self.assertContains(
            response,
            "waterpoint-visibility-badge--active",
        )
        self.assertContains(
            response,
            "waterpoint-visibility-badge--inactive",
        )
        self.assertContains(response, self.ward.name)
        self.assertContains(response, self.other_ward.name)
        self.assertContains(
            response,
            f"{alpha.latitude}, {alpha.longitude}",
        )
        self.assertContains(response, "Available")
        self.assertContains(response, "None")
        self.assertContains(response, self.edit_url(alpha))
        self.assertContains(response, self.edit_url(zebra))
        self.assertContains(response, self.deactivate_url(alpha))
        self.assertNotContains(response, self.deactivate_url(zebra))
        self.assertContains(response, self.reactivate_url(zebra))
        self.assertNotContains(response, self.reactivate_url(alpha))

    def test_list_shows_empty_state(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No water points have been added yet.")

    def test_list_escapes_water_point_name_html(self):
        self.create_water_point(name="<script>alert('point')</script>")
        self.client.force_login(self.admin)

        response = self.client.get(self.list_url())

        self.assertContains(
            response,
            "&lt;script&gt;alert(&#x27;point&#x27;)&lt;/script&gt;",
        )
        self.assertNotContains(
            response,
            "<script>alert('point')</script>",
        )

    def test_create_page_renders_form_fields_without_status(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.create_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "dashboard/waterpoint_form.html",
        )
        self.assertContains(response, "New water point")
        for field_name in (
            "name",
            "ward",
            "latitude",
            "longitude",
            "is_active",
            "photo",
        ):
            with self.subTest(field_name=field_name):
                self.assertContains(response, f'name="{field_name}"')
        self.assertNotContains(response, 'name="status"')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "Add water point")
        self.assertContains(response, "Kibarani")
        self.assertContains(response, "Mtwapa")
        self.assertContains(response, "Select a ward")
        form = response.context["form"]
        self.assertEqual(
            list(form.fields.keys()),
            [
                "name",
                "ward",
                "latitude",
                "longitude",
                "is_active",
                "photo",
            ],
        )
        self.assertEqual(
            list(form.fields["ward"].queryset),
            [self.ward, self.other_ward],
        )
        self.assertIs(form["is_active"].value(), True)

    def test_administrator_can_create_water_point_and_status_is_ignored(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.create_url(),
            self.valid_form_data(
                name="  Misufini New Borehole  ",
                status=WaterPoint.Status.FAULTY,
            ),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point = WaterPoint.objects.get()
        self.assertEqual(water_point.name, "Misufini New Borehole")
        self.assertEqual(water_point.ward, self.ward)
        self.assertEqual(water_point.latitude, Decimal("-3.604800"))
        self.assertEqual(water_point.longitude, Decimal("39.846200"))
        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)
        self.assertTrue(water_point.is_active)
        self.assertFalse(bool(water_point.photo))
        self.assertContains(response, "Water point Misufini New Borehole added.")
        self.assertContains(response, "site-message--success")

    def test_superuser_can_create_inactive_water_point(self):
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.create_url(),
            {
                "name": "Inactive New Point",
                "ward": self.other_ward.pk,
                "latitude": "-3.610000",
                "longitude": "39.850000",
            },
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point = WaterPoint.objects.get()
        self.assertEqual(water_point.ward, self.other_ward)
        self.assertFalse(water_point.is_active)
        self.assertEqual(water_point.status, WaterPoint.Status.WORKING)

    def test_create_rejects_invalid_fields_and_preserves_input(self):
        self.client.force_login(self.admin)
        cases = (
            (
                "blank-name",
                self.valid_form_data(name="   "),
                "name",
                WATERPOINT_NAME_ERROR,
            ),
            (
                "missing-ward",
                {
                    key: value
                    for key, value in self.valid_form_data().items()
                    if key != "ward"
                },
                "ward",
                WATERPOINT_WARD_ERROR,
            ),
            (
                "invalid-ward",
                self.valid_form_data(ward=999999),
                "ward",
                WATERPOINT_WARD_ERROR,
            ),
            (
                "latitude-too-high",
                self.valid_form_data(
                    name="Preserve This Name",
                    latitude="91",
                ),
                "latitude",
                None,
            ),
            (
                "longitude-too-low",
                self.valid_form_data(longitude="-181"),
                "longitude",
                None,
            ),
            (
                "latitude-not-number",
                self.valid_form_data(latitude="not-a-number"),
                "latitude",
                None,
            ),
        )

        for label, data, field, message in cases:
            with self.subTest(case=label):
                response = self.client.post(self.create_url(), data)

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response,
                    "dashboard/waterpoint_form.html",
                )
                self.assertIn(
                    field,
                    response.context["form"].errors,
                )
                if message is not None:
                    self.assertContains(response, message)
                if data.get("name") == "Preserve This Name":
                    self.assertContains(response, "Preserve This Name")

        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_create_accepts_valid_photo_upload(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.create_url(),
            self.valid_form_data(photo=self.make_image()),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point = WaterPoint.objects.get()
        self.assertTrue(
            water_point.photo.name.startswith("water_point_photos/")
        )
        self.assertTrue(water_point.photo.path.startswith(self._media_root))
        self.assertTrue(bool(water_point.photo))

    def test_create_rejects_invalid_photo_uploads(self):
        self.client.force_login(self.admin)
        cases = (
            (
                "not-an-image",
                SimpleUploadedFile(
                    "photo.png",
                    b"not an image",
                    content_type="image/png",
                ),
                "Upload a valid image.",
            ),
            (
                "disallowed-gif",
                self.make_image("GIF", "photo.gif"),
                "Upload a JPEG, PNG or WebP image.",
            ),
        )

        for label, upload, message in cases:
            with self.subTest(case=label):
                response = self.client.post(
                    self.create_url(),
                    self.valid_form_data(photo=upload),
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn("photo", response.context["form"].errors)
                self.assertContains(response, message)

        with patch("apps.waterpoints.validators.MAX_PHOTO_SIZE", 10):
            response = self.client.post(
                self.create_url(),
                self.valid_form_data(photo=self.make_image()),
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["form"].errors)
        self.assertContains(response, "Photo must be 5 MB or smaller.")
        self.assertEqual(WaterPoint.objects.count(), 0)

    def test_edit_page_prefills_form_and_shows_derived_status(self):
        water_point = self.create_water_point(
            status=WaterPoint.Status.FAULTY,
            is_active=False,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.edit_url(water_point))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "dashboard/waterpoint_form.html",
        )
        self.assertContains(response, "Edit water point")
        self.assertContains(response, "Faulty")
        self.assertContains(
            response,
            "derived from linked reports and cannot be edited here.",
        )
        self.assertNotContains(response, 'name="status"')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "Save changes")
        self.assertContains(response, self.edit_url(water_point))
        form = response.context["form"]
        self.assertEqual(form.initial["name"], water_point.name)
        self.assertEqual(form.initial["ward"], self.ward.pk)
        self.assertFalse(form.initial["is_active"])

    def test_edit_updates_details_preserves_status_and_existing_photo(self):
        water_point = self.create_water_point(
            status=WaterPoint.Status.FAULTY,
            photo=self.make_image(),
        )
        original_photo_name = water_point.photo.name
        self.client.force_login(self.admin)

        response = self.client.post(
            self.edit_url(water_point),
            self.valid_form_data(
                name="  Renamed Borehole  ",
                ward=self.other_ward.pk,
                latitude="-3.610000",
                longitude="39.850000",
                status=WaterPoint.Status.WORKING,
            ),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point.refresh_from_db()
        self.assertEqual(water_point.name, "Renamed Borehole")
        self.assertEqual(water_point.ward, self.other_ward)
        self.assertEqual(water_point.latitude, Decimal("-3.610000"))
        self.assertEqual(water_point.longitude, Decimal("39.850000"))
        self.assertTrue(water_point.is_active)
        self.assertEqual(water_point.status, WaterPoint.Status.FAULTY)
        self.assertEqual(water_point.photo.name, original_photo_name)
        self.assertContains(response, "Water point Renamed Borehole updated.")
        self.assertContains(response, "site-message--success")

    def test_edit_can_replace_and_clear_photo(self):
        water_point = self.create_water_point(photo=self.make_image())
        original_photo_name = water_point.photo.name
        self.client.force_login(self.admin)

        response = self.client.post(
            self.edit_url(water_point),
            self.valid_form_data(photo=self.make_image(filename="new.png")),
        )

        self.assertEqual(response.status_code, 302)
        water_point.refresh_from_db()
        self.assertNotEqual(water_point.photo.name, original_photo_name)
        self.assertTrue(
            water_point.photo.name.startswith("water_point_photos/")
        )

        response = self.client.post(
            self.edit_url(water_point),
            self.valid_form_data(**{"photo-clear": "on"}),
        )

        self.assertEqual(response.status_code, 302)
        water_point.refresh_from_db()
        self.assertFalse(bool(water_point.photo))

    def test_edit_rejects_invalid_fields_without_changes(self):
        water_point = self.create_water_point()
        self.client.force_login(self.admin)

        response = self.client.post(
            self.edit_url(water_point),
            self.valid_form_data(
                name="Preserve Edited Name",
                latitude="91",
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "dashboard/waterpoint_form.html",
        )
        self.assertIn(
            "latitude",
            response.context["form"].errors,
        )
        self.assertContains(response, "Preserve Edited Name")
        water_point.refresh_from_db()
        self.assertEqual(water_point.name, "Misufini Borehole")
        self.assertEqual(water_point.latitude, Decimal("-3.604800"))

    def test_unknown_water_point_returns_404(self):
        self.client.force_login(self.admin)

        for method, url in (
            ("get", reverse("admin-waterpoint-edit", args=[999999])),
            ("post", reverse("admin-waterpoint-edit", args=[999999])),
            ("post", reverse("admin-waterpoint-deactivate", args=[999999])),
            ("post", reverse("admin-waterpoint-reactivate", args=[999999])),
        ):
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url, {})
                self.assertEqual(response.status_code, 404)

    def test_deactivate_and_reactivate_preserve_linked_data_and_visibility(
        self,
    ):
        water_point = self.create_water_point(
            status=WaterPoint.Status.FAULTY,
            photo="water_point_photos/2026/12/demo.png",
        )
        report = Report.objects.create(
            reference="KWP-ABCDEFGH",
            water_point=water_point,
            category=Report.Category.NO_WATER,
            description="Reported fault description",
            reporter_phone="+254712345678",
            status=Report.Status.VERIFIED,
        )
        assignment = Assignment.objects.create(
            report=report,
            technician=self.technician,
            assigned_by=self.admin,
        )
        report_update = ReportUpdate.objects.create(
            report=report,
            from_status=Report.Status.REPORTED,
            to_status=Report.Status.VERIFIED,
            changed_by=self.admin,
        )
        self.client.force_login(self.admin)

        response = self.client.post(
            self.deactivate_url(water_point),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point.refresh_from_db()
        self.assertFalse(water_point.is_active)
        self.assertEqual(water_point.status, WaterPoint.Status.FAULTY)
        self.assertEqual(water_point.name, "Misufini Borehole")
        self.assertEqual(water_point.ward, self.ward)
        self.assertEqual(water_point.latitude, Decimal("-3.604800"))
        self.assertEqual(water_point.longitude, Decimal("39.846200"))
        self.assertEqual(
            water_point.photo.name,
            "water_point_photos/2026/12/demo.png",
        )
        self.assertTrue(Report.objects.filter(pk=report.pk).exists())
        self.assertTrue(Assignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(
            ReportUpdate.objects.filter(pk=report_update.pk).exists()
        )
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.VERIFIED)
        self.assertContains(response, "Water point Misufini Borehole deactivated.")
        self.assertContains(response, "site-message--success")
        self.assertContains(response, "Inactive")
        self.assertContains(response, self.reactivate_url(water_point))
        self.assertNotContains(response, self.deactivate_url(water_point))

        public_detail = self.client.get(
            reverse("waterpoint-detail", args=[water_point.pk])
        )
        self.assertEqual(public_detail.status_code, 404)
        api_response = self.client.get(reverse("api-waterpoint-list"))
        self.assertNotIn(
            water_point.pk,
            [item["id"] for item in api_response.json()],
        )

        response = self.client.post(
            self.reactivate_url(water_point),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point.refresh_from_db()
        self.assertTrue(water_point.is_active)
        self.assertEqual(water_point.status, WaterPoint.Status.FAULTY)
        self.assertEqual(water_point.photo.name, "water_point_photos/2026/12/demo.png")
        self.assertContains(response, "Water point Misufini Borehole reactivated.")
        self.assertContains(response, "Active")
        self.assertContains(response, self.deactivate_url(water_point))
        self.assertNotContains(response, self.reactivate_url(water_point))
        public_detail = self.client.get(
            reverse("waterpoint-detail", args=[water_point.pk])
        )
        self.assertEqual(public_detail.status_code, 200)

    def test_state_actions_are_idempotent(self):
        water_point = self.create_water_point(is_active=False)
        self.client.force_login(self.admin)

        response = self.client.post(
            self.deactivate_url(water_point),
            follow=True,
        )

        self.assertRedirects(response, self.list_url())
        water_point.refresh_from_db()
        self.assertFalse(water_point.is_active)
        self.assertEqual(
            WaterPoint.objects.filter(pk=water_point.pk).count(),
            1,
        )

    def test_get_requests_to_state_actions_return_405(self):
        water_point = self.create_water_point()
        self.client.force_login(self.admin)

        for url in (
            self.deactivate_url(water_point),
            self.reactivate_url(water_point),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 405)

        water_point.refresh_from_db()
        self.assertTrue(water_point.is_active)

    def test_waterpoint_management_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".waterpoint-list", css)
        self.assertIn(".waterpoint-item", css)
        self.assertIn(".waterpoint-visibility-badge--active", css)
        self.assertIn(".waterpoint-visibility-badge--inactive", css)
        self.assertIn(".waterpoint-form", css)
