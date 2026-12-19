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


class NearbyWaterPointAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")
        cls.near_point = WaterPoint.objects.create(
            name="Near Point",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.805000"),
            status=WaterPoint.Status.WORKING,
        )
        cls.second_point = WaterPoint.objects.create(
            name="Second Point",
            ward=cls.ward,
            latitude=Decimal("-3.605000"),
            longitude=Decimal("39.800000"),
            status=WaterPoint.Status.FAULTY,
        )
        cls.inactive_point = WaterPoint.objects.create(
            name="Inactive Point",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.800000"),
            is_active=False,
        )
        for index in range(4):
            WaterPoint.objects.create(
                name=f"Farther Point {index}",
                ward=cls.ward,
                latitude=Decimal("-3.700000") - Decimal(str(index)) / 100,
                longitude=Decimal("39.900000"),
            )

    def test_url_and_public_access(self):
        self.assertEqual(reverse("api-waterpoint-nearby"), "/api/waterpoints/nearby/")

        response = self.client.get(
            reverse("api-waterpoint-nearby"),
            {"latitude": "-3.600000", "longitude": "39.800000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")

    def test_returns_nearest_five_active_points_with_distance(self):
        response = self.client.get(
            reverse("api-waterpoint-nearby"),
            {"latitude": "-3.600000", "longitude": "39.800000"},
        )
        data = response.json()

        self.assertEqual(len(data), 5)
        self.assertEqual(data[0]["name"], "Near Point")
        self.assertEqual(data[1]["name"], "Second Point")
        self.assertNotIn("Inactive Point", {item["name"] for item in data})
        self.assertEqual(
            set(data[0].keys()),
            {
                "id",
                "name",
                "ward",
                "latitude",
                "longitude",
                "status",
                "distance_m",
            },
        )
        self.assertEqual(data[0]["ward"], "Kibarani")
        self.assertIsInstance(data[0]["latitude"], float)
        self.assertIsInstance(data[0]["longitude"], float)
        self.assertIsInstance(data[0]["distance_m"], float)
        self.assertEqual(data[0]["status"], "working")
        self.assertEqual(data[1]["status"], "faulty")
        self.assertGreater(data[0]["distance_m"], 0)
        self.assertGreater(data[1]["distance_m"], data[0]["distance_m"])

    def test_returns_empty_list_when_no_active_points_exist(self):
        WaterPoint.objects.update(is_active=False)

        response = self.client.get(
            reverse("api-waterpoint-nearby"),
            {"latitude": "-3.600000", "longitude": "39.800000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_rejects_missing_or_invalid_parameters(self):
        invalid_queries = (
            {},
            {"latitude": "-3.6"},
            {"longitude": "39.8"},
            {"latitude": "abc", "longitude": "39.8"},
            {"latitude": "-3.6", "longitude": "abc"},
            {"latitude": "91", "longitude": "39.8"},
            {"latitude": "-91", "longitude": "39.8"},
            {"latitude": "-3.6", "longitude": "181"},
            {"latitude": "-3.6", "longitude": "-181"},
            {"latitude": "nan", "longitude": "39.8"},
            {"latitude": "-3.6", "longitude": "inf"},
        )

        for params in invalid_queries:
            with self.subTest(params=params):
                response = self.client.get(
                    reverse("api-waterpoint-nearby"), params
                )
                self.assertEqual(response.status_code, 400)
                self.assertTrue(
                    "latitude" in response.json()
                    or "longitude" in response.json()
                )
