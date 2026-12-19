import os
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.waterpoints.models import Ward, WaterPoint

DEFAULT_ADMIN_PASSWORD = "DemoAdminPass123!"
DEFAULT_TECHNICIAN_PASSWORD = "DemoTechPass123!"

DEMO_WARD = "Kibarani"

DEMO_WATER_POINTS = (
    {
        "name": "Misufini Community Borehole",
        "latitude": Decimal("-3.604800"),
        "longitude": Decimal("39.846200"),
        "status": WaterPoint.Status.WORKING,
        "is_active": True,
    },
    {
        "name": "Misufini Market Public Tap",
        "latitude": Decimal("-3.607100"),
        "longitude": Decimal("39.849000"),
        "status": WaterPoint.Status.WORKING,
        "is_active": True,
    },
    {
        "name": "Kibarani Dispensary Borehole",
        "latitude": Decimal("-3.610500"),
        "longitude": Decimal("39.842500"),
        "status": WaterPoint.Status.FAULTY,
        "is_active": True,
    },
    {
        "name": "Misufini Primary School Tap",
        "latitude": Decimal("-3.602300"),
        "longitude": Decimal("39.851200"),
        "status": WaterPoint.Status.WORKING,
        "is_active": True,
    },
    {
        "name": "Kibarani Grounds Public Tap",
        "latitude": Decimal("-3.613200"),
        "longitude": Decimal("39.848100"),
        "status": WaterPoint.Status.FAULTY,
        "is_active": True,
    },
    {
        "name": "Old Misufini Well",
        "latitude": Decimal("-3.599200"),
        "longitude": Decimal("39.844300"),
        "status": WaterPoint.Status.WORKING,
        "is_active": False,
    },
)


class Command(BaseCommand):
    help = (
        "Load repeatable demo data for local development: Kibarani ward, "
        "Misufini water points and demo staff users."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--admin-password",
            default=os.environ.get("DEMO_ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD),
            help="Password for the seeded demo administrator.",
        )
        parser.add_argument(
            "--technician-password",
            default=os.environ.get(
                "DEMO_TECHNICIAN_PASSWORD", DEFAULT_TECHNICIAN_PASSWORD
            ),
            help="Password for the seeded demo technician.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        ward, _ = Ward.objects.get_or_create(name=DEMO_WARD)

        for point in DEMO_WATER_POINTS:
            WaterPoint.objects.update_or_create(
                ward=ward,
                name=point["name"],
                defaults={
                    "latitude": point["latitude"],
                    "longitude": point["longitude"],
                    "status": point["status"],
                    "is_active": point["is_active"],
                },
            )

        User = get_user_model()
        self._ensure_user(
            User,
            username="demo_admin",
            password=options["admin_password"],
            role=User.Role.ADMINISTRATOR,
        )
        self._ensure_user(
            User,
            username="demo_technician",
            password=options["technician_password"],
            role=User.Role.TECHNICIAN,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {DEMO_WARD} ward, {len(DEMO_WATER_POINTS)} water points "
                "and 2 demo staff users."
            )
        )

    def _ensure_user(self, User, username, password, role):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"role": role},
        )
        if created:
            user.set_password(password)
            user.save(update_fields=["password"])
        elif user.role != role:
            user.role = role
            user.save(update_fields=["role"])
