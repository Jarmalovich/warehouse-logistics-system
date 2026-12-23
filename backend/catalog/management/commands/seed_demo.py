"""Наполнение локальной базы демонстрационными данными WareTrack."""

from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from catalog.models import Barcode, Counterparty, Product, ProductAttribute, Unit
from stock.models import StockBalance, StockDocument, StockDocumentLine, StockMovement
from stock.services import post_document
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
        "attributes": [("Сорт", "Арабика"), ("Обжарка", "Средняя")],
    },
    {
        "sku": "SUGAR-WHITE",
        "name": "Сахар-песок (весовой)",
        "unit": "кг",
        "description": "Белый сахар-песок, продажа на развес.",
        "barcodes": ["4600000000022"],
        "attributes": [("Вид", "Сахар-песок")],
    },
    {
        "sku": "BOX-403020",
        "name": "Коробка картонная 400 × 300 × 200 мм",
        "unit": "шт",
        "description": "Четырёхклапанная гофрокоробка.",
        "barcodes": ["4600000000039"],
        "attributes": [("Материал", "Гофрокартон"), ("Толщина", "3 мм")],
    },
    {
        "sku": "FILM-500-300",
        "name": "Стрейч-плёнка 500 мм × 300 м",
        "unit": "шт",
        "description": "Палетная растягивающаяся плёнка.",
        "barcodes": ["4600000000053"],
        "attributes": [("Ширина", "500 мм")],
    },
    {
        "sku": "OIL-SUN-1L",
        "name": "Масло подсолнечное, 1 л",
        "unit": "л",
        "description": "Рафинированное подсолнечное масло.",
        "barcodes": ["4600000000060"],
        "attributes": [("Тип", "Рафинированное")],
    },
]

COUNTERPARTIES = [
    {"code": "SUP-001", "name": "ООО «ТоргСнаб»", "kind": Counterparty.Kind.SUPPLIER},
    {"code": "SUP-002", "name": "АО «Северный поставщик»", "kind": Counterparty.Kind.SUPPLIER},
    {"code": "CUS-001", "name": "ООО «СкладСервис»", "kind": Counterparty.Kind.CUSTOMER},
    {"code": "CUS-002", "name": "ИП Смирнов", "kind": Counterparty.Kind.CUSTOMER},
    {"code": "BOTH-001", "name": "ООО «ТрансЛогистик»", "kind": Counterparty.Kind.BOTH},
]


class Command(BaseCommand):
    help = "Создаёт демонстрационные справочники, складскую структуру, документы и остатки."

    @transaction.atomic
    def handle(self, *args, **options):
        units = {}
        for code, name in UNITS:
            unit, _ = Unit.objects.update_or_create(
                code=code,
                defaults={"name": name},
            )
            units[code] = unit

        warehouses = {}
        cells = {}
        for warehouse_data in WAREHOUSES:
            warehouse, _ = Warehouse.objects.update_or_create(
                code=warehouse_data["code"],
                defaults={"name": warehouse_data["name"]},
            )
            warehouses[warehouse_data["code"]] = warehouse
            for zone_data in warehouse_data["zones"]:
                zone, _ = StorageZone.objects.update_or_create(
                    warehouse=warehouse,
                    code=zone_data["code"],
                    defaults={"name": zone_data["name"]},
                )
                for cell_code in zone_data["cells"]:
                    cell, _ = StorageCell.objects.update_or_create(
                        zone=zone,
                        code=cell_code,
                    )
                    cells[(warehouse_data["code"], zone_data["code"], cell_code)] = cell

        products = {}
        for product_data in PRODUCTS:
            product, _ = Product.objects.update_or_create(
                sku=product_data["sku"],
                defaults={
                    "name": product_data["name"],
                    "unit": units[product_data["unit"]],
                    "description": product_data["description"],
                },
            )
            products[product_data["sku"]] = product
            for barcode_code in product_data["barcodes"]:
                Barcode.objects.update_or_create(
                    code=barcode_code,
                    defaults={"product": product},
                )
            for attribute_name, attribute_value in product_data.get("attributes", []):
                ProductAttribute.objects.update_or_create(
                    product=product,
                    name=attribute_name,
                    defaults={"value": attribute_value},
                )

        counterparties = {}
        for counterparty_data in COUNTERPARTIES:
            counterparty, _ = Counterparty.objects.update_or_create(
                code=counterparty_data["code"],
                defaults={
                    "name": counterparty_data["name"],
                    "kind": counterparty_data["kind"],
                },
            )
            counterparties[counterparty_data["code"]] = counterparty

        def cell(warehouse_code, zone_code, cell_code):
            return cells[(warehouse_code, zone_code, cell_code)]

        def add_document(
            number,
            doc_type,
            warehouse_code,
            lines,
            *,
            counterparty_code=None,
            destination_code=None,
            note="",
            days_ago=0,
            posted=True,
        ):
            if StockDocument.objects.filter(number=number).exists():
                return
            document = StockDocument.objects.create(
                number=number,
                doc_type=doc_type,
                warehouse=warehouses[warehouse_code],
                destination_warehouse=(
                    warehouses[destination_code] if destination_code else None
                ),
                counterparty=(
                    counterparties[counterparty_code] if counterparty_code else None
                ),
                note=note,
                document_date=timezone.now() - timedelta(days=days_ago),
            )
            for line in lines:
                line_data = dict(line)
                line_data["product"] = products[line_data["product"]]
                line_data["quantity"] = Decimal(str(line_data["quantity"]))
                StockDocumentLine.objects.create(document=document, **line_data)
            if posted:
                post_document(document)

        add_document(
            "ПРИХ-000001",
            "receipt",
            "WH-01",
            [
                {"product": "COF-ARABICA", "quantity": "24", "to_cell": cell("WH-01", "A", "A-01-01")},
                {"product": "SUGAR-WHITE", "quantity": "15", "to_cell": cell("WH-01", "A", "A-01-02")},
                {"product": "BOX-403020", "quantity": "120", "to_cell": cell("WH-01", "A", "A-02-01")},
                {"product": "FILM-500-300", "quantity": "40", "to_cell": cell("WH-01", "A", "A-02-02")},
                {"product": "OIL-SUN-1L", "quantity": "30", "to_cell": cell("WH-01", "B", "B-01-01")},
            ],
            counterparty_code="SUP-001",
            note="Первичное поступление товара на основной склад.",
            days_ago=5,
        )
        add_document(
            "ПРИХ-000002",
            "receipt",
            "WH-02",
            [
                {"product": "BOX-403020", "quantity": "50", "to_cell": cell("WH-02", "C", "C-01-01")},
                {"product": "FILM-500-300", "quantity": "20", "to_cell": cell("WH-02", "C", "C-01-02")},
            ],
            counterparty_code="SUP-002",
            note="Поступление на резервный склад.",
            days_ago=4,
        )
        add_document(
            "ПЕРМ-000003",
            "transfer",
            "WH-01",
            [
                {
                    "product": "COF-ARABICA",
                    "quantity": "6",
                    "from_cell": cell("WH-01", "A", "A-01-01"),
                    "to_cell": cell("WH-01", "A", "A-01-02"),
                },
            ],
            destination_code="WH-01",
            note="Перемещение кофе в соседнюю ячейку.",
            days_ago=3,
        )
        add_document(
            "ОТГР-000004",
            "issue",
            "WH-01",
            [
                {"product": "COF-ARABICA", "quantity": "4", "from_cell": cell("WH-01", "A", "A-01-01")},
                {"product": "BOX-403020", "quantity": "10", "from_cell": cell("WH-01", "A", "A-02-01")},
            ],
            counterparty_code="CUS-001",
            note="Отгрузка по заказу получателя.",
            days_ago=2,
        )
        add_document(
            "ИНВ-000005",
            "inventory",
            "WH-01",
            [
                {"product": "COF-ARABICA", "quantity": "12", "cell": cell("WH-01", "A", "A-01-01")},
                {"product": "BOX-403020", "quantity": "110", "cell": cell("WH-01", "A", "A-02-01")},
                {"product": "FILM-500-300", "quantity": "42", "cell": cell("WH-01", "A", "A-02-02")},
            ],
            note="Плановая инвентаризация зоны A.",
            days_ago=1,
        )
        add_document(
            "ОТГР-000006",
            "issue",
            "WH-01",
            [
                {"product": "SUGAR-WHITE", "quantity": "2", "from_cell": cell("WH-01", "A", "A-01-02")},
            ],
            counterparty_code="CUS-002",
            note="Черновик отгрузки для демонстрации.",
            posted=False,
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Демо-данные готовы: "
                f"единиц измерения — {Unit.objects.count()}, "
                f"складов — {Warehouse.objects.count()}, "
                f"зон — {StorageZone.objects.count()}, "
                f"ячеек — {StorageCell.objects.count()}, "
                f"позиций номенклатуры — {Product.objects.count()}, "
                f"штрихкодов — {Barcode.objects.count()}, "
                f"характеристик — {ProductAttribute.objects.count()}, "
                f"контрагентов — {Counterparty.objects.count()}, "
                f"документов — {StockDocument.objects.count()}, "
                f"остатков — {StockBalance.objects.count()}, "
                f"движений — {StockMovement.objects.count()}."
            )
        )
