from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    """Create users with the role required by the application."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMINISTRATOR)
        return super().create_superuser(username, email, password, **extra_fields)

    def create_user(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", User.Role.TECHNICIAN)
        return super().create_user(username, email, password, **extra_fields)


class User(AbstractUser):
    """Staff user with an explicit administrator or technician role."""

    class Role(models.TextChoices):
        ADMINISTRATOR = "administrator", "Administrator"
        TECHNICIAN = "technician", "Technician"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.TECHNICIAN,
        help_text="Administrators manage users, water points, reports and advisories.",
    )
    phone_number = models.CharField(
        max_length=20,
        blank=True,
        help_text="Staff contact phone number.",
    )

    objects = UserManager()

    @property
    def is_administrator(self):
        return self.role == self.Role.ADMINISTRATOR or self.is_superuser

    @property
    def is_technician(self):
        return self.role == self.Role.TECHNICIAN and not self.is_superuser
