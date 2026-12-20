from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import StorageCell, StorageZone, Warehouse


class WarehouseModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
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
        cls.reserve_zone = StorageZone.objects.create(
            warehouse=cls.reserve,
            code="A",
            name="Зона A",
        )
        cls.cell_a1 = StorageCell.objects.create(zone=cls.zone_a, code="A-01-01")
        cls.cell_a2 = StorageCell.objects.create(zone=cls.zone_a, code="A-02-01")
        cls.cell_b1 = StorageCell.objects.create(zone=cls.zone_b, code="A-01-01")

    def test_string_representations(self):
        self.assertEqual(str(self.main), "WH-01 — Основной склад")
        self.assertEqual(str(self.zone_a), "WH-01 / A — Зона A")
        self.assertEqual(str(self.cell_a1), "WH-01 / A / A-01-01")

    def test_warehouse_code_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Warehouse.objects.create(code="WH-01", name="Дубль")

    def test_zone_code_is_unique_within_warehouse(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StorageZone.objects.create(
                    warehouse=self.main,
                    code="A",
                    name="Дубль зоны",
                )

    def test_same_zone_code_is_allowed_in_another_warehouse(self):
        self.assertEqual(self.reserve_zone.warehouse_id, self.reserve.pk)
        self.assertEqual(self.reserve_zone.code, self.zone_a.code)

    def test_cell_code_is_unique_within_zone(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StorageCell.objects.create(zone=self.zone_a, code="A-01-01")

    def test_same_cell_code_is_allowed_in_another_zone(self):
        self.assertEqual(self.cell_a1.code, self.cell_b1.code)
        self.assertNotEqual(self.cell_a1.zone_id, self.cell_b1.zone_id)

    def test_deleting_zone_cascades_to_cells(self):
        zone_id = self.zone_a.pk

        self.zone_a.delete()

        self.assertFalse(StorageCell.objects.filter(zone_id=zone_id).exists())

    def test_deleting_warehouse_cascades_to_zones_and_cells(self):
        warehouse_id = self.main.pk
        zone_ids = list(
            StorageZone.objects.filter(warehouse_id=warehouse_id).values_list(
                "pk", flat=True
            )
        )

        self.main.delete()

        self.assertFalse(StorageZone.objects.filter(warehouse_id=warehouse_id).exists())
        self.assertFalse(StorageCell.objects.filter(zone_id__in=zone_ids).exists())
