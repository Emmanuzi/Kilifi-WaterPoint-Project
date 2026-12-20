from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import include, path
from django.views import View

from .permissions import (
    AdministratorRequiredMixin,
    TechnicianRequiredMixin,
    administrator_required,
    technician_required,
)

User = get_user_model()


@administrator_required
def admin_function_view(request):
    return HttpResponse("admin function")


@technician_required
def technician_function_view(request):
    return HttpResponse("technician function")


class AdminClassView(AdministratorRequiredMixin, View):
    def get(self, request):
        return HttpResponse("admin class")

    def post(self, request):
        return HttpResponse("admin class post")


class TechnicianClassView(TechnicianRequiredMixin, View):
    def get(self, request):
        return HttpResponse("technician class")


urlpatterns = [
    path("accounts/", include("apps.accounts.urls")),
    path("test/admin-function/", admin_function_view),
    path("test/technician-function/", technician_function_view),
    path("test/admin-class/", AdminClassView.as_view()),
    path("test/technician-class/", TechnicianClassView.as_view()),
]


@override_settings(ROOT_URLCONF="apps.accounts.test_permissions")
class RoleAccessHelperTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="permissions-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
        )
        cls.technician = User.objects.create_user(
            username="permissions-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="permissions-superuser",
            email="superuser@example.com",
            password=cls.password,
        )
        cls.inactive_admin = User.objects.create_user(
            username="inactive-permissions-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            is_active=False,
        )
        cls.inactive_technician = User.objects.create_user(
            username="inactive-permissions-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            is_active=False,
        )

    def assert_redirects_to_login(self, response, original_path):
        self.assertEqual(response.status_code, 302)
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, "/accounts/login/")
        self.assertEqual(
            parse_qs(parsed.query),
            {"next": [original_path]},
        )

    def test_anonymous_function_requests_redirect_to_login_with_next(self):
        for path in ("/test/admin-function/", "/test/technician-function/"):
            with self.subTest(path=path):
                response = self.client.get(path)

                self.assert_redirects_to_login(response, path)

    def test_anonymous_class_requests_redirect_to_login_with_next(self):
        for path in ("/test/admin-class/", "/test/technician-class/"):
            with self.subTest(path=path):
                response = self.client.get(path)

                self.assert_redirects_to_login(response, path)

    def test_login_redirect_preserves_query_string(self):
        for path in (
            "/test/admin-function/?status=open&page=2",
            "/test/technician-class/?filter=assigned",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)

                self.assert_redirects_to_login(response, path)

    def test_wrong_role_receives_403_for_function_and_class_views(self):
        self.client.force_login(self.technician)
        for path in ("/test/admin-function/", "/test/admin-class/"):
            with self.subTest(role="technician", path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403)

        self.client.force_login(self.admin)
        for path in ("/test/technician-function/", "/test/technician-class/"):
            with self.subTest(role="administrator", path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403)

    def test_allowed_roles_access_function_and_class_views(self):
        self.client.force_login(self.admin)
        for path, content in (
            ("/test/admin-function/", "admin function"),
            ("/test/admin-class/", "admin class"),
        ):
            with self.subTest(role="administrator", path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, content)

        self.client.force_login(self.technician)
        for path, content in (
            ("/test/technician-function/", "technician function"),
            ("/test/technician-class/", "technician class"),
        ):
            with self.subTest(role="technician", path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, content)

    def test_authorized_class_view_allows_post_requests(self):
        self.client.force_login(self.admin)

        response = self.client.post("/test/admin-class/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "admin class post")

    def test_superuser_has_administrator_access_only(self):
        self.client.force_login(self.superuser)

        for path in ("/test/admin-function/", "/test/admin-class/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

        for path in ("/test/technician-function/", "/test/technician-class/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403)

    def test_inactive_staff_cannot_access_protected_views(self):
        cases = (
            (self.inactive_admin, "/test/admin-function/"),
            (self.inactive_admin, "/test/admin-class/"),
            (self.inactive_technician, "/test/technician-function/"),
            (self.inactive_technician, "/test/technician-class/"),
        )

        for user, path in cases:
            with self.subTest(username=user.username, path=path):
                self.client.force_login(user)

                response = self.client.get(path)

                self.assert_redirects_to_login(response, path)

    def test_decorators_preserve_view_metadata(self):
        self.assertEqual(admin_function_view.__name__, "admin_function_view")
        self.assertEqual(
            technician_function_view.__name__,
            "technician_function_view",
        )
        self.assertEqual(admin_function_view.__module__, __name__)
