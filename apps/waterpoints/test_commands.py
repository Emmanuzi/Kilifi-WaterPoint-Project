from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from .models import Ward, WaterPoint

User = get_user_model()


class SeedDemoDataCommandTests(TestCase):
    def run_seed(self, **options):
        call_command(
            "seed_demo_data",
            stdout=StringIO(),
            verbosity=0,
            **options,
        )

    def test_seed_creates_expected_slice_one_data(self):
        self.run_seed()

        ward = Ward.objects.get(name="Kibarani")
        points = WaterPoint.objects.filter(ward=ward)

        self.assertEqual(points.count(), 6)
        self.assertTrue(
            points.filter(status=WaterPoint.Status.WORKING).exists()
        )
        self.assertTrue(
            points.filter(status=WaterPoint.Status.FAULTY).exists()
        )
        self.assertTrue(points.filter(is_active=False).exists())
        self.assertTrue(points.filter(is_active=True).exists())
        for point in points:
            point.full_clean()

        admin = User.objects.get(username="demo_admin")
        technician = User.objects.get(username="demo_technician")
        self.assertEqual(admin.role, User.Role.ADMINISTRATOR)
        self.assertTrue(admin.check_password("DemoAdminPass123!"))
        self.assertEqual(technician.role, User.Role.TECHNICIAN)
        self.assertTrue(technician.check_password("DemoTechPass123!"))

    def test_seed_is_idempotent_and_preserves_unrelated_records(self):
        unrelated_ward = Ward.objects.create(name="Unrelated Ward")
        unrelated_point = WaterPoint.objects.create(
            name="Unrelated Point",
            ward=unrelated_ward,
            latitude=Decimal("-3.5"),
            longitude=Decimal("39.7"),
        )

        self.run_seed()
        counts_after_first_run = (
            Ward.objects.count(),
            WaterPoint.objects.count(),
            User.objects.count(),
        )
        self.run_seed()

        self.assertEqual(
            (
                Ward.objects.count(),
                WaterPoint.objects.count(),
                User.objects.count(),
            ),
            counts_after_first_run,
        )
        self.assertTrue(Ward.objects.filter(pk=unrelated_ward.pk).exists())
        self.assertTrue(WaterPoint.objects.filter(pk=unrelated_point.pk).exists())

    def test_seed_accepts_password_options(self):
        self.run_seed(
            admin_password="CustomAdminPass123!",
            technician_password="CustomTechPass123!",
        )

        self.assertTrue(
            User.objects.get(username="demo_admin").check_password(
                "CustomAdminPass123!"
            )
        )
        self.assertTrue(
            User.objects.get(username="demo_technician").check_password(
                "CustomTechPass123!"
            )
        )
