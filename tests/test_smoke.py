from django.test import SimpleTestCase
from django.urls import reverse


class HomePageSmokeTests(SimpleTestCase):
    def test_home_page_loads(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")

    def test_home_url_name_resolves_to_site_root(self):
        self.assertEqual(reverse("home"), "/")
