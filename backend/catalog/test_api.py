from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from .models import Barcode, Counterparty, Product, ProductAttribute, Unit


class CatalogAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="catalog_admin",
            email="catalog_admin@example.com",
            password="test-password-123",
        )
        cls.kg = Unit.objects.create(code="кг", name="Килограмм")
        cls.pcs = Unit.objects.create(code="шт", name="Штука")
        cls.coffee = Product.objects.create(
            name="Кофе в зёрнах",
            sku="COF-001",
            unit=cls.kg,
            description="Арабика",
        )
        cls.first_barcode = Barcode.objects.create(
            code="4600000000015",
            product=cls.coffee,
        )
        cls.second_barcode = Barcode.objects.create(
            code="4600000000046",
            product=cls.coffee,
        )
        cls.attribute = ProductAttribute.objects.create(
            product=cls.coffee,
            name="Сорт",
            value="Арабика",
        )
        cls.box = Product.objects.create(
            name="Коробка картонная",
            sku="BOX-001",
            unit=cls.pcs,
        )
        cls.supplier = Counterparty.objects.create(
            code="SUP-001",
            name="ООО «Поставщик»",
            kind=Counterparty.Kind.SUPPLIER,
        )

    def setUp(self):
        self.client.force_authenticate(self.admin_user)

    def test_units_list_returns_reference_data(self):
        response = self.client.get("/api/v1/units/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response["Content-Type"])
        data = response.json()
        self.assertIsInstance(data, list)
        by_code = {item["code"]: item for item in data}
        self.assertEqual(set(by_code), {"кг", "шт"})
        self.assertEqual(
            by_code["кг"],
            {"id": self.kg.pk, "code": "кг", "name": "Килограмм"},
        )
        self.assertEqual(
            by_code["шт"],
            {"id": self.pcs.pk, "code": "шт", "name": "Штука"},
        )

    def test_units_endpoint_is_read_only(self):
        post_response = self.client.post(
            "/api/v1/units/",
            {"code": "т", "name": "Тонна"},
            format="json",
        )
        delete_response = self.client.delete(f"/api/v1/units/{self.kg.pk}/")

        self.assertEqual(post_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)
        self.assertFalse(Unit.objects.filter(code="т").exists())
        self.assertTrue(Unit.objects.filter(pk=self.kg.pk).exists())

    def test_counterparties_list_returns_kind_display(self):
        response = self.client.get("/api/v1/counterparties/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [
                {
                    "id": self.supplier.pk,
                    "code": "SUP-001",
                    "name": "ООО «Поставщик»",
                    "kind": "supplier",
                    "kind_display": "Поставщик",
                }
            ],
        )

    def test_products_list_returns_unit_and_barcodes(self):
        response = self.client.get("/api/v1/products/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response["Content-Type"])
        data = response.json()
        self.assertIsInstance(data, list)
        by_sku = {item["sku"]: item for item in data}
        self.assertEqual(set(by_sku), {"COF-001", "BOX-001"})

        coffee = by_sku["COF-001"]
        self.assertEqual(
            set(coffee),
            {"id", "name", "sku", "unit", "description", "barcodes", "attributes"},
        )
        self.assertEqual(coffee["name"], "Кофе в зёрнах")
        self.assertEqual(coffee["description"], "Арабика")
        self.assertEqual(set(coffee["unit"]), {"id", "code", "name"})
        self.assertEqual(
            coffee["unit"],
            {"id": self.kg.pk, "code": "кг", "name": "Килограмм"},
        )
        self.assertEqual(set(coffee["barcodes"][0]), {"id", "code"})
        self.assertEqual(
            [barcode["code"] for barcode in coffee["barcodes"]],
            ["4600000000015", "4600000000046"],
        )
        self.assertEqual(
            coffee["attributes"],
            [{"id": self.attribute.pk, "name": "Сорт", "value": "Арабика"}],
        )

        box = by_sku["BOX-001"]
        self.assertEqual(
            set(box),
            {"id", "name", "sku", "unit", "description", "barcodes", "attributes"},
        )
        self.assertEqual(box["barcodes"], [])
        self.assertEqual(box["attributes"], [])
        self.assertEqual(box["unit"]["code"], "шт")

    def test_product_detail_returns_nested_data(self):
        response = self.client.get(f"/api/v1/products/{self.coffee.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sku"], "COF-001")
        self.assertEqual(len(response.json()["barcodes"]), 2)

    def test_catalog_api_is_read_only(self):
        post_response = self.client.post(
            "/api/v1/products/",
            {"name": "Новый товар", "sku": "NEW-001", "unit": self.kg.pk},
            format="json",
        )
        put_response = self.client.put(
            f"/api/v1/products/{self.coffee.pk}/",
            {
                "name": "Изменённый товар",
                "sku": "COF-001",
                "unit": self.kg.pk,
            },
            format="json",
        )
        patch_response = self.client.patch(
            f"/api/v1/products/{self.coffee.pk}/",
            {"name": "Изменённый товар"},
            format="json",
        )
        delete_response = self.client.delete(f"/api/v1/products/{self.coffee.pk}/")

        self.assertEqual(post_response.status_code, 405)
        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(patch_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)
        self.assertFalse(Product.objects.filter(sku="NEW-001").exists())
        self.assertEqual(
            Product.objects.get(pk=self.coffee.pk).name,
            "Кофе в зёрнах",
        )
