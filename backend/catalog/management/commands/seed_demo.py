"""Наполнение локальной базы демонстрационными справочниками и номенклатурой."""

from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.models import Barcode, Product, Unit
from warehouse.models import StorageCell, StorageZone, Warehouse


UNITS = [
    ("кг", "Килограмм"),
    ("л", "Литр"),
    ("шт", "Штука"),
]

WAREHOUSES = [
    {
        "code": "WH-01",
        "name": "Основной склад",
        "zones": [
            {
                "code": "A",
                "name": "Зона A — стеллажное хранение",
                "cells": ["A-01-01", "A-01-02", "A-02-01", "A-02-02"],
            },
            {
                "code": "B",
                "name": "Зона B — напольное хранение",
                "cells": ["B-01-01", "B-01-02"],
            },
        ],
    },
    {
        "code": "WH-02",
        "name": "Резервный склад",
        "zones": [
            {
                "code": "C",
                "name": "Зона C — стеллажное хранение",
                "cells": ["C-01-01", "C-01-02"],
            },
        ],
    },
]

PRODUCTS = [
    {
        "sku": "COF-ARABICA",
        "name": "Кофе в зёрнах Arabica (весовой)",
        "unit": "кг",
        "description": "Обжаренные кофейные зёрна, продажа на развес.",
        "barcodes": ["4600000000015", "4600000000046"],
    },
    {
        "sku": "SUGAR-WHITE",
        "name": "Сахар-песок (весовой)",
        "unit": "кг",
        "description": "Белый сахар-песок, продажа на развес.",
        "barcodes": ["4600000000022"],
    },
    {
        "sku": "BOX-403020",
        "name": "Коробка картонная 400 × 300 × 200 мм",
        "unit": "шт",
        "description": "Четырёхклапанная гофрокоробка.",
        "barcodes": ["4600000000039"],
    },
    {
        "sku": "FILM-500-300",
        "name": "Стрейч-плёнка 500 мм × 300 м",
        "unit": "шт",
        "description": "Палетная растягивающаяся плёнка.",
        "barcodes": ["4600000000053"],
    },
    {
        "sku": "OIL-SUN-1L",
        "name": "Масло подсолнечное, 1 л",
        "unit": "л",
        "description": "Рафинированное подсолнечное масло.",
        "barcodes": ["4600000000060"],
    },
]


class Command(BaseCommand):
    help = "Создаёт демонстрационные справочники, складскую структуру и номенклатуру."

    @transaction.atomic
    def handle(self, *args, **options):
        units = {}
        for code, name in UNITS:
            unit, _ = Unit.objects.update_or_create(
                code=code,
                defaults={"name": name},
            )
            units[code] = unit

        for warehouse_data in WAREHOUSES:
            warehouse, _ = Warehouse.objects.update_or_create(
                code=warehouse_data["code"],
                defaults={"name": warehouse_data["name"]},
            )
            for zone_data in warehouse_data["zones"]:
                zone, _ = StorageZone.objects.update_or_create(
                    warehouse=warehouse,
                    code=zone_data["code"],
                    defaults={"name": zone_data["name"]},
                )
                for cell_code in zone_data["cells"]:
                    StorageCell.objects.update_or_create(
                        zone=zone,
                        code=cell_code,
                    )

        for product_data in PRODUCTS:
            product, _ = Product.objects.update_or_create(
                sku=product_data["sku"],
                defaults={
                    "name": product_data["name"],
                    "unit": units[product_data["unit"]],
                    "description": product_data["description"],
                },
            )
            for barcode_code in product_data["barcodes"]:
                Barcode.objects.update_or_create(
                    code=barcode_code,
                    defaults={"product": product},
                )

        self.stdout.write(
            self.style.SUCCESS(
                "Демо-данные готовы: "
                f"единиц измерения — {Unit.objects.count()}, "
                f"складов — {Warehouse.objects.count()}, "
                f"зон — {StorageZone.objects.count()}, "
                f"ячеек — {StorageCell.objects.count()}, "
                f"позиций номенклатуры — {Product.objects.count()}, "
                f"штрихкодов — {Barcode.objects.count()}."
            )
        )
