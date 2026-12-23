import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from stock.models import StockBalance, StockDocument, StockMovement
from warehouse.models import StorageCell, StorageZone, Warehouse

from .models import Barcode, Counterparty, Product, ProductAttribute, Unit


class CatalogModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = Unit.objects.create(code="шт", name="Штука")
        cls.product = Product.objects.create(
            name="Кофе в зёрнах",
            sku="COF-001",
            unit=cls.unit,
            description="Арабика",
        )

    def test_string_representations(self):
        self.assertEqual(str(self.unit), "Штука (шт)")
        self.assertEqual(str(self.product), "Кофе в зёрнах (COF-001)")

    def test_unit_code_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Unit.objects.create(code="шт", name="Дубль")

    def test_sku_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.create(
                    name="Другой кофе",
                    sku="COF-001",
                    unit=self.unit,
                )

    def test_product_can_have_multiple_barcodes(self):
        Barcode.objects.create(product=self.product, code="4600000000015")
        Barcode.objects.create(product=self.product, code="4600000000046")

        self.assertEqual(self.product.barcodes.count(), 2)

    def test_barcode_code_is_unique(self):
        Barcode.objects.create(product=self.product, code="4600000000015")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Barcode.objects.create(product=self.product, code="4600000000015")

    def test_product_can_have_characteristics(self):
        attribute = ProductAttribute.objects.create(
            product=self.product, name="Сорт", value="Арабика"
        )

        self.assertEqual(str(attribute), "Сорт: Арабика")
        self.assertEqual(self.product.attributes.count(), 1)

    def test_product_characteristic_name_is_unique_per_product(self):
        ProductAttribute.objects.create(product=self.product, name="Сорт", value="Арабика")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductAttribute.objects.create(
                    product=self.product, name="Сорт", value="Робуста"
                )

    def test_deleting_product_cascades_to_characteristics(self):
        attribute = ProductAttribute.objects.create(
            product=self.product, name="Сорт", value="Арабика"
        )
        self.product.delete()

        self.assertFalse(ProductAttribute.objects.filter(pk=attribute.pk).exists())

    def test_deleting_product_cascades_to_barcodes_but_not_unit(self):
        barcode = Barcode.objects.create(
            product=self.product,
            code="4600000000015",
        )
        unit_id = self.unit.pk

        self.product.delete()

        self.assertFalse(Barcode.objects.filter(pk=barcode.pk).exists())
        self.assertTrue(Unit.objects.filter(pk=unit_id).exists())

    def test_unit_with_products_is_protected_from_deletion(self):
        with self.assertRaises(ProtectedError):
            self.unit.delete()


class SeedDemoCommandTests(TestCase):
    def test_seed_demo_creates_data_and_is_idempotent(self):
        out = StringIO()
        call_command("seed_demo", stdout=out)

        first_counts = (
            Unit.objects.count(),
            Warehouse.objects.count(),
            StorageZone.objects.count(),
            StorageCell.objects.count(),
            Product.objects.count(),
            Barcode.objects.count(),
            Counterparty.objects.count(),
            StockDocument.objects.count(),
            StockBalance.objects.count(),
            StockMovement.objects.count(),
        )
        self.assertEqual(first_counts, (3, 2, 3, 8, 5, 6, 5, 6, 8, 13))
        self.assertIn("Демо-данные готовы", out.getvalue())
        self.assertEqual(
            StockDocument.objects.filter(status=StockDocument.Status.POSTED).count(),
            5,
        )
        self.assertEqual(
            StockDocument.objects.get(number="ОТГР-000006").status,
            StockDocument.Status.DRAFT,
        )
        self.assertEqual(
            StockBalance.objects.get(
                product__sku="COF-ARABICA",
                cell__zone__warehouse__code="WH-01",
                cell__code="A-01-01",
            ).quantity,
            12,
        )

        out = StringIO()
        call_command("seed_demo", stdout=out)

        second_counts = (
            Unit.objects.count(),
            Warehouse.objects.count(),
            StorageZone.objects.count(),
            StorageCell.objects.count(),
            Product.objects.count(),
            Barcode.objects.count(),
            Counterparty.objects.count(),
            StockDocument.objects.count(),
            StockBalance.objects.count(),
            StockMovement.objects.count(),
        )
        self.assertEqual(second_counts, first_counts)
        self.assertEqual(
            Product.objects.get(sku="COF-ARABICA").barcodes.count(),
            2,
        )
        self.assertEqual(ProductAttribute.objects.count(), 7)
        self.assertEqual(
            list(
                ProductAttribute.objects.filter(product__sku="COF-ARABICA")
                .order_by("name")
                .values_list("name", "value")
            ),
            [("Обжарка", "Средняя"), ("Сорт", "Арабика")],
        )


class EnsureAdminCommandTests(TestCase):
    @patch.dict(
        os.environ,
        {
            "DJANGO_SUPERUSER_USERNAME": "deploy_admin",
            "DJANGO_SUPERUSER_EMAIL": "deploy_admin@example.com",
            "DJANGO_SUPERUSER_PASSWORD": "Deploy-Pass-12345",
        },
    )
    def test_ensure_admin_creates_superuser_once(self):
        call_command("ensure_admin", stdout=StringIO())
        call_command("ensure_admin", stdout=StringIO())

        user = get_user_model().objects.get(username="deploy_admin")
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertEqual(user.email, "deploy_admin@example.com")
        self.assertTrue(user.check_password("Deploy-Pass-12345"))
        self.assertEqual(
            get_user_model().objects.filter(username="deploy_admin").count(),
            1,
        )
        self.assertIn("Администратор", list(user.groups.values_list("name", flat=True)))
