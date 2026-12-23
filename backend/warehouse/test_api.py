from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import StorageCell, StorageZone, Warehouse


class WarehouseAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="warehouse_admin",
            email="warehouse_admin@example.com",
            password="test-password-123",
        )
        cls.main = Warehouse.objects.create(code="WH-01", name="Основной склад")
        cls.reserve = Warehouse.objects.create(code="WH-02", name="Резервный склад")
        cls.zone_a = StorageZone.objects.create(
            warehouse=cls.main,
            code="A",
            name="Зона A",
        )
        cls.zone_b = StorageZone.objects.create(
            warehouse=cls.main,
            code="B",
            name="Зона B",
        )
        cls.cell_a1 = StorageCell.objects.create(zone=cls.zone_a, code="A-01-01")
        cls.cell_a2 = StorageCell.objects.create(zone=cls.zone_a, code="A-01-02")
        cls.cell_b1 = StorageCell.objects.create(zone=cls.zone_b, code="B-01-01")

    def setUp(self):
        self.client.force_authenticate(self.admin_user)

    def test_warehouses_list_returns_nested_structure(self):
        response = self.client.get("/api/v1/warehouses/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response["Content-Type"])
        data = response.json()
        self.assertIsInstance(data, list)
        by_code = {item["code"]: item for item in data}
        self.assertEqual(set(by_code), {"WH-01", "WH-02"})

        main = by_code["WH-01"]
        self.assertEqual(set(main), {"id", "code", "name", "zones"})
        self.assertEqual(main["name"], "Основной склад")
        zones = {zone["code"]: zone for zone in main["zones"]}
        self.assertEqual(set(zones), {"A", "B"})
        self.assertEqual(set(zones["A"]), {"id", "code", "name", "cells"})
        self.assertEqual(set(zones["A"]["cells"][0]), {"id", "code"})
        self.assertEqual(zones["A"]["name"], "Зона A")
        self.assertEqual(
            zones["A"]["cells"],
            [
                {"id": self.cell_a1.pk, "code": "A-01-01"},
                {"id": self.cell_a2.pk, "code": "A-01-02"},
            ],
        )
        self.assertEqual(
            zones["B"]["cells"],
            [{"id": self.cell_b1.pk, "code": "B-01-01"}],
        )
        self.assertEqual(by_code["WH-02"]["zones"], [])

    def test_warehouse_detail_returns_nested_zones(self):
        response = self.client.get(f"/api/v1/warehouses/{self.main.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], "WH-01")
        self.assertEqual(len(response.json()["zones"]), 2)

    def test_warehouses_api_is_read_only(self):
        post_response = self.client.post(
            "/api/v1/warehouses/",
            {"code": "WH-03", "name": "Новый склад"},
            format="json",
        )
        put_response = self.client.put(
            f"/api/v1/warehouses/{self.main.pk}/",
            {"code": "WH-01", "name": "Изменённый склад"},
            format="json",
        )
        patch_response = self.client.patch(
            f"/api/v1/warehouses/{self.main.pk}/",
            {"name": "Изменённый склад"},
            format="json",
        )
        delete_response = self.client.delete(f"/api/v1/warehouses/{self.main.pk}/")

        self.assertEqual(post_response.status_code, 405)
        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(patch_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)
        self.assertFalse(Warehouse.objects.filter(code="WH-03").exists())
        self.assertEqual(
            Warehouse.objects.get(pk=self.main.pk).name,
            "Основной склад",
        )
