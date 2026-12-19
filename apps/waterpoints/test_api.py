from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import Ward, WaterPoint


class WaterPointListAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.active_working = WaterPoint.objects.create(
            name="Misufini Borehole",
            ward=cls.ward,
            latitude=Decimal("-3.604800"),
            longitude=Decimal("39.846200"),
            status=WaterPoint.Status.WORKING,
            is_active=True,
        )
        cls.active_faulty = WaterPoint.objects.create(
            name="Misufini Market Tap",
            ward=cls.ward,
            latitude=Decimal("-3.607100"),
            longitude=Decimal("39.849000"),
            status=WaterPoint.Status.FAULTY,
            is_active=True,
        )
        cls.inactive = WaterPoint.objects.create(
            name="Old Misufini Well",
            ward=cls.ward,
            latitude=Decimal("-3.599200"),
            longitude=Decimal("39.844300"),
            status=WaterPoint.Status.WORKING,
            is_active=False,
        )

    def test_endpoint_url_and_public_access(self):
        self.assertEqual(reverse("api-waterpoint-list"), "/api/waterpoints/")

        response = self.client.get(reverse("api-waterpoint-list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

    def test_returns_only_active_water_points(self):
        response = self.client.get(reverse("api-waterpoint-list"))
        data = response.json()

        self.assertEqual(
            {item["name"] for item in data},
            {"Misufini Borehole", "Misufini Market Tap"},
        )
        self.assertNotIn("Old Misufini Well", {item["name"] for item in data})

    def test_response_fields_and_types(self):
        response = self.client.get(reverse("api-waterpoint-list"))
        item = response.json()[0]

        self.assertEqual(
            set(item.keys()),
            {"id", "name", "ward", "latitude", "longitude", "status"},
        )
        self.assertEqual(item["ward"], "Kibarani")
        self.assertIsInstance(item["latitude"], float)
        self.assertIsInstance(item["longitude"], float)
        self.assertEqual(item["status"], "working")
        self.assertEqual(item["latitude"], float(Decimal("-3.604800")))
        self.assertEqual(item["longitude"], float(Decimal("39.846200")))

    def test_results_are_ordered_by_name(self):
        response = self.client.get(reverse("api-waterpoint-list"))
        names = [item["name"] for item in response.json()]

        self.assertEqual(names, ["Misufini Borehole", "Misufini Market Tap"])

    def test_empty_list_when_no_active_water_points_exist(self):
        WaterPoint.objects.update(is_active=False)

        response = self.client.get(reverse("api-waterpoint-list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
