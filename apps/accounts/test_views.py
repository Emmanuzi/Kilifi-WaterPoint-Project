from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()


class StaffAuthenticationTests(TestCase):
    password = "StrongPassword123!"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="amina-admin",
            password=cls.password,
            role=User.Role.ADMINISTRATOR,
            first_name="Amina",
            last_name="Juma",
        )
        cls.technician = User.objects.create_user(
            username="bob-technician",
            password=cls.password,
            role=User.Role.TECHNICIAN,
        )
        cls.superuser = User.objects.create_superuser(
            username="root-admin",
            email="root-admin@example.com",
            password=cls.password,
        )
        cls.inactive_staff = User.objects.create_user(
            username="inactive-staff",
            password=cls.password,
            role=User.Role.TECHNICIAN,
            is_active=False,
        )

    def test_auth_urls_and_settings(self):
        self.assertEqual(reverse("login"), "/accounts/login/")
        self.assertEqual(reverse("logout"), "/accounts/logout/")
        self.assertEqual(settings.LOGIN_URL, "login")
        self.assertEqual(settings.LOGIN_REDIRECT_URL, "home")
        self.assertEqual(settings.LOGOUT_REDIRECT_URL, "home")

    def test_login_page_renders_public_form_with_accessible_fields(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertContains(response, "Staff login")
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'action="/accounts/login/"')
        self.assertContains(response, 'for="id_username"')
        self.assertContains(response, 'for="id_password"')
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'type="password"')
        self.assertContains(response, 'autocomplete="username"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, "Log in")
        self.assertNotContains(response, "Invalid username or password")

    def test_login_page_preserves_safe_next_in_hidden_input(self):
        next_url = "/reports/track/?reference=KWP-ABCDEFGH"

        response = self.client.get(reverse("login"), {"next": next_url})

        self.assertEqual(response.context["next"], next_url)
        self.assertContains(
            response,
            f'name="next" value="{next_url}"',
        )

    def test_login_page_omits_unsafe_next(self):
        for unsafe_next in (
            "https://evil.example/phish",
            "//evil.example/phish",
            "javascript:alert(1)",
        ):
            with self.subTest(next=unsafe_next):
                response = self.client.get(
                    reverse("login"),
                    {"next": unsafe_next},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["next"], "")
                self.assertNotContains(response, 'name="next"')
                self.assertNotContains(response, "evil.example")

    def test_login_redirects_to_safe_next_for_all_staff_roles(self):
        next_url = "/reports/track/?reference=KWP-ABCDEFGH"
        cases = (
            (self.admin, self.password),
            (self.technician, self.password),
            (self.superuser, self.password),
        )

        for user, password in cases:
            with self.subTest(username=user.username):
                self.client.logout()

                response = self.client.post(
                    reverse("login"),
                    {
                        "username": user.username,
                        "password": password,
                        "next": next_url,
                    },
                )

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, next_url)
                self.assertEqual(
                    self.client.session.get("_auth_user_id"),
                    str(user.pk),
                )

    def test_login_without_next_redirects_by_role(self):
        cases = (
            (self.admin, self.password, reverse("admin-report-queue")),
            (self.technician, self.password, reverse("technician-jobs")),
            (self.superuser, self.password, reverse("admin-report-queue")),
        )

        for user, password, expected_url in cases:
            with self.subTest(username=user.username):
                self.client.logout()

                response = self.client.post(
                    reverse("login"),
                    {
                        "username": user.username,
                        "password": password,
                    },
                )

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, expected_url)
                self.assertIn("_auth_user_id", self.client.session)

    def test_login_ignores_unsafe_next_and_uses_role_dashboard(self):
        cases = (
            (self.admin, self.password, reverse("admin-report-queue")),
            (self.technician, self.password, reverse("technician-jobs")),
            (self.superuser, self.password, reverse("admin-report-queue")),
        )

        for user, password, expected_url in cases:
            for unsafe_next in (
                "https://evil.example/phish",
                "//evil.example/phish",
                "javascript:alert(1)",
            ):
                with self.subTest(
                    username=user.username,
                    next=unsafe_next,
                ):
                    self.client.logout()

                    response = self.client.post(
                        reverse("login"),
                        {
                            "username": user.username,
                            "password": password,
                            "next": unsafe_next,
                        },
                    )

                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response.url, expected_url)
                    self.assertIn("_auth_user_id", self.client.session)

    def test_invalid_login_shows_one_generic_error_and_no_session(self):
        cases = (
            (self.admin.username, "wrong-password"),
            ("missing-user", self.password),
            ("", ""),
        )

        for username, password in cases:
            with self.subTest(username=username):
                response = self.client.post(
                    reverse("login"),
                    {
                        "username": username,
                        "password": password,
                        "next": "/map/",
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "accounts/login.html")
                self.assertContains(
                    response,
                    "Invalid username or password. Please try again.",
                )
                self.assertContains(
                    response,
                    'name="next" value="/map/"',
                )
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_staff_cannot_login(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": self.inactive_staff.username,
                "password": self.password,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Invalid username or password. Please try again.",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_authenticated_user_visiting_login_redirects_away(self):
        cases = (
            (self.admin, reverse("admin-report-queue")),
            (self.technician, reverse("technician-jobs")),
            (self.superuser, reverse("admin-report-queue")),
        )

        for user, dashboard_url in cases:
            with self.subTest(username=user.username):
                self.client.force_login(user)

                response = self.client.get(reverse("login"))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, dashboard_url)

                response = self.client.get(
                    reverse("login"),
                    {"next": "/map/"},
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, "/map/")

                response = self.client.get(
                    reverse("login"),
                    {"next": "https://evil.example/"},
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.url, dashboard_url)

    def test_protected_dashboard_login_returns_to_original_page(self):
        queue_url = reverse("admin-report-queue")

        response = self.client.get(queue_url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            f"{reverse('login')}?next={queue_url}",
        )

        login_response = self.client.post(
            reverse("login"),
            {
                "username": self.admin.username,
                "password": self.password,
                "next": queue_url,
            },
        )
        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.url, queue_url)

        queue_response = self.client.get(login_response.url)
        self.assertEqual(queue_response.status_code, 200)

    def test_login_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse("login"),
            {
                "username": self.admin.username,
                "password": self.password,
            },
        )
        self.assertEqual(response.status_code, 403)

        page = client.get(reverse("login"))
        csrf_token = page.cookies["csrftoken"].value
        response = client.post(
            reverse("login"),
            {
                "username": self.admin.username,
                "password": self.password,
                "csrfmiddlewaretoken": csrf_token,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", client.session)

    def test_anonymous_header_shows_staff_login_only(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/accounts/login/"')
        self.assertContains(response, "Staff login")
        self.assertContains(response, 'href="/map/"')
        self.assertContains(response, 'href="/reports/track/"')
        self.assertNotContains(response, "Logout")
        self.assertNotContains(response, "Dashboard")
        self.assertNotContains(response, 'href="/dashboard/reports/"')
        self.assertNotContains(response, 'href="/dashboard/jobs/"')
        self.assertNotContains(response, self.admin.username)
        self.assertNotContains(response, 'href="/accounts/logout/"')

    def test_authenticated_header_shows_full_name_and_post_logout(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Amina Juma")
        self.assertContains(response, 'href="/dashboard/reports/"')
        self.assertContains(response, ">Dashboard</a>")
        self.assertContains(response, 'action="/accounts/logout/"')
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, "Logout")
        self.assertContains(response, 'type="submit"')
        self.assertNotContains(response, "Staff login")
        self.assertNotContains(response, 'href="/accounts/logout/"')

    def test_authenticated_header_falls_back_to_username(self):
        self.client.force_login(self.technician)

        response = self.client.get(reverse("map"))

        self.assertContains(response, self.technician.username)
        self.assertContains(response, 'href="/dashboard/jobs/"')
        self.assertContains(response, ">Dashboard</a>")
        self.assertNotContains(response, 'href="/dashboard/reports/"')
        self.assertContains(response, "Logout")
        self.assertNotContains(response, "Staff login")

    def test_authenticated_header_shows_admin_dashboard_for_superuser(self):
        self.client.force_login(self.superuser)

        response = self.client.get(reverse("home"))

        self.assertContains(response, 'href="/dashboard/reports/"')
        self.assertContains(response, ">Dashboard</a>")
        self.assertNotContains(response, 'href="/dashboard/jobs/"')

    def test_authenticated_header_escapes_display_name(self):
        user = User.objects.create_user(
            username="xss-staff",
            password=self.password,
            role=User.Role.TECHNICIAN,
            first_name="<script>alert(1)</script>",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(
            response,
            "&lt;script&gt;alert(1)&lt;/script&gt;",
        )

    def test_public_pages_remain_accessible_with_anonymous_header(self):
        for url in (
            reverse("home"),
            reverse("map"),
            reverse("report-create"),
            reverse("report-track"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Staff login")
                self.assertNotContains(response, "Logout")
                self.assertNotContains(response, "Dashboard")

    def test_logout_post_clears_session_and_redirects_home(self):
        self.client.force_login(self.admin)
        self.assertIn("_auth_user_id", self.client.session)

        response = self.client.post(reverse("logout"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

        home_response = self.client.get(reverse("home"))
        self.assertContains(home_response, "Staff login")
        self.assertNotContains(home_response, "Amina Juma")
        self.assertNotContains(home_response, "Logout")
        self.assertNotContains(home_response, "Dashboard")

    def test_logout_get_is_rejected_and_keeps_session(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("logout"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(
            self.client.session.get("_auth_user_id"),
            str(self.admin.pk),
        )

    def test_logout_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        home_response = client.get(reverse("home"))
        csrf_token = home_response.cookies["csrftoken"].value

        response = client.post(reverse("logout"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            client.session.get("_auth_user_id"),
            str(self.admin.pk),
        )

        response = client.post(
            reverse("logout"),
            {"csrfmiddlewaretoken": csrf_token},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", client.session)

    def test_auth_styles_are_present(self):
        css = (settings.BASE_DIR / "static" / "css" / "main.css").read_text()

        self.assertIn(".site-header__menu", css)
        self.assertIn(".site-account__name", css)
        self.assertIn(".site-account__logout-button", css)
        self.assertIn(".login-page", css)
        self.assertIn(".login-form", css)
        self.assertIn(".login-form__error", css)
