from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from warehouse.models import StorageCell, StorageZone, Warehouse

from .models import Barcode, Product, Unit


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
        )
        self.assertEqual(first_counts, (3, 2, 3, 8, 5, 6))
        self.assertIn("Демо-данные готовы", out.getvalue())

        out = StringIO()
        call_command("seed_demo", stdout=out)

        second_counts = (
            Unit.objects.count(),
            Warehouse.objects.count(),
            StorageZone.objects.count(),
            StorageCell.objects.count(),
            Product.objects.count(),
            Barcode.objects.count(),
        )
        self.assertEqual(second_counts, first_counts)
        self.assertEqual(
            Product.objects.get(sku="COF-ARABICA").barcodes.count(),
            2,
        )
