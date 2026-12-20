from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase


class HealthViewTests(TestCase):
    def test_health_reports_ok(self):
        response = self.client.get(reverse("health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ok", "service": "weartrack", "database": "ok"},
        )

    def test_health_allows_only_get(self):
        response = self.client.post(reverse("health"))

        self.assertEqual(response.status_code, 405)

    def test_root_redirects_to_admin(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("admin:index"))

    def test_admin_login_page_is_available(self):
        response = self.client.get(reverse("admin:login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "WareTrack")


class ApiRootTests(APITestCase):
    def test_api_root_lists_available_resources(self):
        response = self.client.get("/api/v1/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"units", "products", "warehouses"})

    def test_api_returns_json_to_api_clients(self):
        response = self.client.get(
            "/api/v1/products/",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response["Content-Type"])
        self.assertIsInstance(response.json(), list)

    def test_browsable_api_is_available_in_browser(self):
        response = self.client.get("/api/v1/products/", HTTP_ACCEPT="text/html")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response["Content-Type"])

    def test_collections_support_head_and_options(self):
        for url in ("/api/v1/units/", "/api/v1/products/", "/api/v1/warehouses/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.head(url).status_code, 200)
                self.assertEqual(self.client.options(url).status_code, 200)


class AdminSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-password-123",
        )

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_model_changelists_open(self):
        url_names = (
            "admin:catalog_unit_changelist",
            "admin:catalog_product_changelist",
            "admin:catalog_barcode_changelist",
            "admin:warehouse_warehouse_changelist",
            "admin:warehouse_storagezone_changelist",
            "admin:warehouse_storagecell_changelist",
        )

        for url_name in url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_model_add_pages_open(self):
        url_names = (
            "admin:catalog_unit_add",
            "admin:catalog_product_add",
            "admin:catalog_barcode_add",
            "admin:warehouse_warehouse_add",
            "admin:warehouse_storagezone_add",
            "admin:warehouse_storagecell_add",
        )

        for url_name in url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
