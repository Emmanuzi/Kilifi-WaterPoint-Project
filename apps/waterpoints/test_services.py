import math
from decimal import Decimal

from django.test import TestCase

from .models import Ward, WaterPoint
from .services import DEFAULT_NEARBY_LIMIT, get_nearby_water_points


class NearbyWaterPointServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ward = Ward.objects.create(name="Kibarani")

        cls.north_point = WaterPoint.objects.create(
            name="North Point",
            ward=cls.ward,
            latitude=Decimal("-3.590000"),
            longitude=Decimal("39.800000"),
        )
        cls.east_point = WaterPoint.objects.create(
            name="East Point",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.820000"),
        )
        cls.inactive_nearby = WaterPoint.objects.create(
            name="Inactive Nearby",
            ward=cls.ward,
            latitude=Decimal("-3.600000"),
            longitude=Decimal("39.800000"),
            is_active=False,
        )
        for index in range(4):
            WaterPoint.objects.create(
                name=f"Far Point {index}",
                ward=cls.ward,
                latitude=Decimal("-3.700000") - Decimal(str(index)) / 100,
                longitude=Decimal("39.900000"),
                is_active=True,
            )

        cls.query_latitude = Decimal("-3.600000")
        cls.query_longitude = Decimal("39.800000")

    def test_returns_active_points_ordered_by_distance_in_metres(self):
        results = list(
            get_nearby_water_points(self.query_latitude, self.query_longitude)
        )

        self.assertEqual(len(results), DEFAULT_NEARBY_LIMIT)
        self.assertEqual(results[0], self.north_point)
        self.assertEqual(results[1], self.east_point)
        self.assertNotIn(self.inactive_nearby, results)
        self.assertGreaterEqual(results[0].distance_m, 1000)
        self.assertLessEqual(results[0].distance_m, 1200)
        self.assertGreater(results[1].distance_m, 2000)
        self.assertLess(results[1].distance_m, 2400)
        self.assertEqual(
            [point.distance_m for point in results],
            sorted(point.distance_m for point in results),
        )
        self.assertTrue(
            all(point.ward_id == self.ward.pk for point in results)
        )

    def test_supports_custom_limit(self):
        results = list(
            get_nearby_water_points(
                self.query_latitude,
                self.query_longitude,
                limit=2,
            )
        )

        self.assertEqual([point.name for point in results], ["North Point", "East Point"])

    def test_default_limit_is_five(self):
        self.assertEqual(DEFAULT_NEARBY_LIMIT, 5)

    def test_related_ward_is_loaded_without_extra_queries(self):
        with self.assertNumQueries(1):
            results = list(
                get_nearby_water_points(
                    self.query_latitude,
                    self.query_longitude,
                )
            )
            self.assertEqual(
                [point.ward.name for point in results],
                ["Kibarani"] * DEFAULT_NEARBY_LIMIT,
            )

    def test_returns_empty_when_no_active_points_exist(self):
        WaterPoint.objects.update(is_active=False)

        self.assertEqual(
            list(get_nearby_water_points(self.query_latitude, self.query_longitude)),
            [],
        )

    def test_rejects_invalid_coordinates_and_limit(self):
        invalid_arguments = (
            {"latitude": 91, "longitude": 39.8},
            {"latitude": -91, "longitude": 39.8},
            {"latitude": -3.6, "longitude": 181},
            {"latitude": -3.6, "longitude": -181},
            {"latitude": math.nan, "longitude": 39.8},
            {"latitude": -3.6, "longitude": math.inf},
            {"latitude": "not-a-number", "longitude": 39.8},
            {"latitude": -3.6, "longitude": None},
            {"latitude": -3.6, "longitude": 39.8, "limit": 0},
            {"latitude": -3.6, "longitude": 39.8, "limit": -1},
            {"latitude": -3.6, "longitude": 39.8, "limit": True},
            {"latitude": -3.6, "longitude": 39.8, "limit": 1.5},
        )

        for arguments in invalid_arguments:
            with self.subTest(arguments=arguments):
                with self.assertRaises(ValueError):
                    get_nearby_water_points(**arguments)
