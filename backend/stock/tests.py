from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from catalog.models import Counterparty, Product, Unit
from warehouse.models import StorageCell, StorageZone, Warehouse

from .models import StockBalance, StockDocument, StockDocumentLine, StockMovement
from .services import post_document, unpost_document

ZERO = Decimal("0")


class StockPostingTests(TestCase):
    def setUp(self):
        self.unit = Unit.objects.create(code="шт", name="Штука")
        self.coffee = Product.objects.create(
            name="Кофе в зёрнах",
            sku="COF-001",
            unit=self.unit,
        )
        self.sugar = Product.objects.create(
            name="Сахар-песок",
            sku="SUG-001",
            unit=self.unit,
        )
        self.supplier = Counterparty.objects.create(
            code="SUP-001",
            name="ООО «Поставщик»",
            kind=Counterparty.Kind.SUPPLIER,
        )
        self.customer = Counterparty.objects.create(
            code="CUS-001",
            name="ООО «Получатель»",
            kind=Counterparty.Kind.CUSTOMER,
        )
        self.main = Warehouse.objects.create(code="WH-01", name="Основной склад")
        self.reserve = Warehouse.objects.create(code="WH-02", name="Резервный склад")
        self.zone_a = StorageZone.objects.create(
            warehouse=self.main,
            code="A",
            name="Зона A",
        )
        self.zone_b = StorageZone.objects.create(
            warehouse=self.main,
            code="B",
            name="Зона B",
        )
        self.cell_a1 = StorageCell.objects.create(zone=self.zone_a, code="A-01-01")
        self.cell_a2 = StorageCell.objects.create(zone=self.zone_a, code="A-01-02")
        self.cell_a3 = StorageCell.objects.create(zone=self.zone_a, code="A-01-03")
        self.cell_b1 = StorageCell.objects.create(zone=self.zone_b, code="B-01-01")
        self.reserve_zone = StorageZone.objects.create(
            warehouse=self.reserve,
            code="C",
            name="Зона C",
        )
        self.reserve_cell = StorageCell.objects.create(
            zone=self.reserve_zone,
            code="C-01-01",
        )

    def create_document(
        self,
        doc_type,
        *lines,
        warehouse=None,
        destination=None,
        counterparty=None,
    ):
        document = StockDocument.objects.create(
            doc_type=doc_type,
            warehouse=warehouse or self.main,
            destination_warehouse=destination,
            counterparty=counterparty,
        )
        for line in lines:
            StockDocumentLine.objects.create(document=document, **line)
        return document

    def stock(self, product, cell):
        return (
            StockBalance.objects.filter(product=product, cell=cell)
            .values_list("quantity", flat=True)
            .first()
            or ZERO
        )

    def seed_stock(self, product, cell, quantity):
        StockBalance.objects.update_or_create(
            product=product,
            cell=cell,
            defaults={"quantity": quantity},
        )

    def test_receipt_posts_stock_and_writes_positive_movement(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("10"),
                "to_cell": self.cell_a1,
            },
            counterparty=self.supplier,
        )

        post_document(document)
        document.refresh_from_db()

        self.assertEqual(document.status, StockDocument.Status.POSTED)
        self.assertIsNotNone(document.posted_at)
        self.assertEqual(document.number, f"ПРИХ-{document.pk:06d}")
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))
        movement = document.movements.get()
        self.assertEqual(movement.quantity_delta, Decimal("10"))
        self.assertEqual(movement.cell, self.cell_a1)
        self.assertEqual(movement.product, self.coffee)

    def test_issue_decreases_stock_and_writes_negative_movement(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "issue",
            {
                "product": self.coffee,
                "quantity": Decimal("4"),
                "from_cell": self.cell_a1,
            },
            counterparty=self.customer,
        )

        post_document(document)

        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("6"))
        self.assertEqual(document.movements.get().quantity_delta, Decimal("-4"))

    def test_issue_rejects_insufficient_stock_and_rolls_back(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("3"))
        document = self.create_document(
            "issue",
            {
                "product": self.coffee,
                "quantity": Decimal("5"),
                "from_cell": self.cell_a1,
            },
        )

        with self.assertRaisesMessage(ValidationError, "Недостаточно товара"):
            post_document(document)

        document.refresh_from_db()
        self.assertEqual(document.status, StockDocument.Status.DRAFT)
        self.assertIsNone(document.posted_at)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("3"))
        self.assertFalse(StockMovement.objects.filter(document=document).exists())

    def test_issue_aggregates_duplicate_lines_before_checking_stock(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("3"))
        document = self.create_document(
            "issue",
            {
                "product": self.coffee,
                "quantity": Decimal("2"),
                "from_cell": self.cell_a1,
            },
            {
                "product": self.coffee,
                "quantity": Decimal("2"),
                "from_cell": self.cell_a1,
            },
        )

        with self.assertRaises(ValidationError):
            post_document(document)

        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("3"))
        document.refresh_from_db()
        self.assertEqual(document.status, StockDocument.Status.DRAFT)

    def test_receipt_rejects_cell_from_another_warehouse(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("1"),
                "to_cell": self.reserve_cell,
            },
        )

        with self.assertRaisesMessage(ValidationError, "не относится к складу"):
            post_document(document)

        self.assertEqual(self.stock(self.coffee, self.reserve_cell), ZERO)

    def test_receipt_rejects_customer_counterparty(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("1"),
                "to_cell": self.cell_a1,
            },
            counterparty=self.customer,
        )

        with self.assertRaisesMessage(ValidationError, "нужен поставщик"):
            post_document(document)

        document.refresh_from_db()
        self.assertEqual(document.status, StockDocument.Status.DRAFT)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), ZERO)

    def test_receipt_rejects_balance_overflow(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("0.001"))
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("99999999999.999"),
                "to_cell": self.cell_a1,
            },
        )

        with self.assertRaisesMessage(ValidationError, "Слишком большое количество"):
            post_document(document)

        document.refresh_from_db()
        self.assertEqual(document.status, StockDocument.Status.DRAFT)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("0.001"))

    def test_non_inventory_document_rejects_zero_quantity(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": ZERO,
                "to_cell": self.cell_a1,
            },
        )

        with self.assertRaisesMessage(ValidationError, "больше нуля"):
            post_document(document)

    def test_empty_document_is_rejected(self):
        document = self.create_document("receipt")

        with self.assertRaisesMessage(ValidationError, "хотя бы одну строку"):
            post_document(document)

    def test_transfer_moves_stock_between_warehouses(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "transfer",
            {
                "product": self.coffee,
                "quantity": Decimal("4"),
                "from_cell": self.cell_a1,
                "to_cell": self.reserve_cell,
            },
            destination=self.reserve,
        )

        post_document(document)

        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("6"))
        self.assertEqual(self.stock(self.coffee, self.reserve_cell), Decimal("4"))
        self.assertEqual(
            sorted(document.movements.values_list("quantity_delta", flat=True)),
            [Decimal("-4"), Decimal("4")],
        )

    def test_transfer_rejects_same_cell(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "transfer",
            {
                "product": self.coffee,
                "quantity": Decimal("1"),
                "from_cell": self.cell_a1,
                "to_cell": self.cell_a1,
            },
            destination=self.main,
        )

        with self.assertRaisesMessage(ValidationError, "должны различаться"):
            post_document(document)

    def test_transfer_requires_destination_warehouse(self):
        document = self.create_document(
            "transfer",
            {
                "product": self.coffee,
                "quantity": Decimal("1"),
                "from_cell": self.cell_a1,
                "to_cell": self.cell_a2,
            },
        )

        with self.assertRaisesMessage(ValidationError, "склад-получатель"):
            post_document(document)

    def test_inventory_writes_off_shortage_and_capitalizes_surplus(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        self.seed_stock(self.sugar, self.cell_a1, Decimal("5"))
        document = self.create_document(
            "inventory",
            {
                "product": self.coffee,
                "quantity": Decimal("8"),
                "cell": self.cell_a1,
            },
            {
                "product": self.sugar,
                "quantity": Decimal("7"),
                "cell": self.cell_a1,
            },
            {
                "product": self.coffee,
                "quantity": Decimal("3"),
                "cell": self.cell_a2,
            },
        )

        post_document(document)

        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("8"))
        self.assertEqual(self.stock(self.sugar, self.cell_a1), Decimal("7"))
        self.assertEqual(self.stock(self.coffee, self.cell_a2), Decimal("3"))
        lines = list(document.lines.order_by("id"))
        self.assertEqual(lines[0].expected_quantity, Decimal("10"))
        self.assertEqual(lines[0].discrepancy, Decimal("-2"))
        self.assertEqual(lines[1].expected_quantity, Decimal("5"))
        self.assertEqual(lines[1].discrepancy, Decimal("2"))
        self.assertEqual(lines[2].expected_quantity, ZERO)
        self.assertEqual(lines[2].discrepancy, Decimal("3"))
        self.assertEqual(document.movements.count(), 3)

    def test_inventory_without_difference_keeps_quantity_and_creates_no_movement(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "inventory",
            {
                "product": self.coffee,
                "quantity": Decimal("10"),
                "cell": self.cell_a1,
            },
        )

        post_document(document)

        line = document.lines.get()
        self.assertEqual(line.expected_quantity, Decimal("10"))
        self.assertEqual(line.discrepancy, ZERO)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))
        self.assertFalse(document.movements.exists())

    def test_inventory_rejects_duplicate_product_and_cell(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "inventory",
            {"product": self.coffee, "quantity": Decimal("9"), "cell": self.cell_a1},
            {"product": self.coffee, "quantity": Decimal("8"), "cell": self.cell_a1},
        )

        with self.assertRaisesMessage(ValidationError, "один раз"):
            post_document(document)

        document.refresh_from_db()
        self.assertEqual(document.status, StockDocument.Status.DRAFT)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))

    def test_database_rejects_negative_quantity(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_document(
                    "inventory",
                    {
                        "product": self.coffee,
                        "quantity": Decimal("-1"),
                        "cell": self.cell_a1,
                    },
                )

    def test_document_number_is_generated_for_each_type(self):
        prefixes = {
            "receipt": "ПРИХ",
            "issue": "ОТГР",
            "transfer": "ПЕРМ",
            "inventory": "ИНВ",
        }
        for doc_type, prefix in prefixes.items():
            with self.subTest(doc_type=doc_type):
                document = self.create_document(doc_type)
                self.assertEqual(document.number, f"{prefix}-{document.pk:06d}")

    def test_cannot_post_posted_document_twice(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("1"),
                "to_cell": self.cell_a1,
            },
        )
        post_document(document)

        with self.assertRaisesMessage(ValidationError, "только черновик"):
            post_document(document)

        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("1"))

    def test_unpost_receipt_restores_previous_balance_and_removes_movements(self):
        document = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("10"),
                "to_cell": self.cell_a1,
            },
        )
        post_document(document)

        unpost_document(document)
        document.refresh_from_db()

        self.assertEqual(document.status, StockDocument.Status.DRAFT)
        self.assertIsNone(document.posted_at)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), ZERO)
        self.assertFalse(StockMovement.objects.filter(document=document).exists())

    def test_unpost_inventory_clears_expected_quantity_and_restores_stock(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        document = self.create_document(
            "inventory",
            {
                "product": self.coffee,
                "quantity": Decimal("7"),
                "cell": self.cell_a1,
            },
        )
        post_document(document)

        unpost_document(document)

        line = document.lines.get()
        self.assertIsNone(line.expected_quantity)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))
        self.assertEqual(document.status, StockDocument.Status.DRAFT)

    def test_unpost_issue_returns_stock_and_removes_movements(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        issue = self.create_document(
            "issue",
            {
                "product": self.coffee,
                "quantity": Decimal("4"),
                "from_cell": self.cell_a1,
            },
        )
        post_document(issue)

        unpost_document(issue)

        issue.refresh_from_db()
        self.assertEqual(issue.status, StockDocument.Status.DRAFT)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))
        self.assertFalse(StockMovement.objects.filter(document=issue).exists())

    def test_unpost_transfer_restores_both_cells(self):
        self.seed_stock(self.coffee, self.cell_a1, Decimal("10"))
        transfer = self.create_document(
            "transfer",
            {
                "product": self.coffee,
                "quantity": Decimal("4"),
                "from_cell": self.cell_a1,
                "to_cell": self.cell_a2,
            },
            destination=self.main,
        )
        post_document(transfer)

        unpost_document(transfer)

        transfer.refresh_from_db()
        self.assertEqual(transfer.status, StockDocument.Status.DRAFT)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("10"))
        self.assertEqual(self.stock(self.coffee, self.cell_a2), ZERO)
        self.assertFalse(StockMovement.objects.filter(document=transfer).exists())

    def test_unpost_receipt_rejected_when_later_movements_exist(self):
        receipt = self.create_document(
            "receipt",
            {
                "product": self.coffee,
                "quantity": Decimal("10"),
                "to_cell": self.cell_a1,
            },
        )
        post_document(receipt)
        issue = self.create_document(
            "issue",
            {
                "product": self.coffee,
                "quantity": Decimal("8"),
                "from_cell": self.cell_a1,
            },
        )
        post_document(issue)

        with self.assertRaisesMessage(ValidationError, "более поздние движения"):
            unpost_document(receipt)

        receipt.refresh_from_db()
        self.assertEqual(receipt.status, StockDocument.Status.POSTED)
        self.assertEqual(self.stock(self.coffee, self.cell_a1), Decimal("2"))
        self.assertTrue(StockMovement.objects.filter(document=receipt).exists())

    def test_cannot_unpost_draft(self):
        document = self.create_document("receipt")

        with self.assertRaisesMessage(ValidationError, "только у проведённого"):
            unpost_document(document)
