import io
import shutil
import tempfile
from decimal import Decimal

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Ward, WaterPoint


class MapPageTests(SimpleTestCase):
    def test_map_page_renders_publicly_with_leaflet_cdn_and_api_hook(self):
        response = self.client.get(reverse("map"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "waterpoints/map.html")
        self.assertContains(response, 'id="map"')
        self.assertContains(response, 'data-waterpoints-url="/api/waterpoints/"')
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.css")
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.js")
        self.assertContains(response, "js/map.js")
        self.assertContains(response, "Loading water points")
        self.assertContains(response, 'role="region"')
        self.assertNotContains(response, 'role="application"')
        self.assertContains(response, "Water point status legend")
        self.assertContains(response, "map-legend__marker--working")
        self.assertContains(response, "map-legend__marker--faulty")
        self.assertContains(response, 'id="map-retry"')
        self.assertContains(response, 'id="near-me-button"')
        self.assertContains(response, 'id="nearby-panel"')
        self.assertContains(response, 'id="nearby-status"')
        self.assertContains(response, 'id="nearby-retry"')
        self.assertContains(response, 'id="nearby-results"')
        self.assertContains(response, 'data-nearby-url="/api/waterpoints/nearby/"')
        self.assertEqual(
            response["Referrer-Policy"], "strict-origin-when-cross-origin"
        )

    def test_map_url_and_home_link(self):
        self.assertEqual(reverse("map"), "/map/")

        response = self.client.get(reverse("home"))

        self.assertContains(response, 'href="/map/"')
        self.assertContains(response, "Open water point map")

    def test_map_script_handles_status_styles_popups_and_attribution(self):
        script = (settings.BASE_DIR / "static" / "js" / "map.js").read_text()

        self.assertIn("wp-marker--", script)
        self.assertIn('working: "Working"', script)
        self.assertIn('faulty: "Faulty"', script)
        self.assertIn("Status: ", script)
        self.assertIn("View details", script)
        self.assertIn("OpenStreetMap", script)
        self.assertIn("attribution", script)
        self.assertIn("referrerPolicy", script)
        self.assertIn("strict-origin-when-cross-origin", script)
        self.assertIn("map-retry", script)
        self.assertIn("water_point", script)
        self.assertIn("focusMarker", script)
        self.assertIn("navigator.geolocation.getCurrentPosition", script)
        self.assertIn("nearbyUrl", script)
        self.assertIn("nearby-retry", script)
        self.assertIn("Your location", script)
        self.assertIn("formatDistance", script)
        self.assertIn("Location access was denied", script)
        self.assertIn("Finding your location timed out", script)
        self.assertIn("renderNearbyResults", script)


class WaterPointDetailViewTests(TestCase):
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
        cls.working_point = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            status=WaterPoint.Status.WORKING,
            is_active=True,
        )
        cls.inactive_point = WaterPoint.objects.create(
            name="Old Misufini Well",
            ward=cls.ward,
            latitude=Decimal("-3.599200"),
            longitude=Decimal("39.844300"),
            status=WaterPoint.Status.WORKING,
            is_active=False,
        )

    def make_photo(self):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="green").save(buffer, format="PNG")
        return SimpleUploadedFile(
            "borehole.png",
            buffer.getvalue(),
            content_type="image/png",
        )

    def test_active_water_point_detail_is_public_and_shows_details(self):
        response = self.client.get(
            reverse("waterpoint-detail", args=[self.working_point.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "waterpoints/waterpoint_detail.html")
        self.assertContains(response, "Misufini Borehole")
        self.assertContains(response, "Kibarani")
        self.assertContains(response, "Working")
        self.assertContains(response, "No photo is available")
        self.assertContains(
            response,
            f'/map/?water_point={self.working_point.pk}',
        )
        self.assertContains(
            response,
            f'/reports/new/?water_point={self.working_point.pk}',
        )
        self.assertContains(response, "Report a fault")
        self.assertNotContains(response, "coming soon")
        self.assertNotContains(response, "button--disabled")

    def test_active_water_point_photo_is_displayed(self):
        self.working_point.photo = self.make_photo()
        self.working_point.save()

        response = self.client.get(
            reverse("waterpoint-detail", args=[self.working_point.pk])
        )

        self.assertContains(response, "<img")
        self.assertContains(response, "Photo of Misufini Borehole")
        self.assertContains(response, "water_point_photos/")
        self.assertNotContains(response, "No photo is available")

    def test_inactive_water_point_detail_returns_404(self):
        response = self.client.get(
            reverse("waterpoint-detail", args=[self.inactive_point.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_missing_water_point_detail_returns_404(self):
        response = self.client.get(reverse("waterpoint-detail", args=[999999]))

        self.assertEqual(response.status_code, 404)
