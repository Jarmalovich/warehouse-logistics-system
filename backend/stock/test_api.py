from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from catalog.models import Counterparty, Product, Unit
from warehouse.models import StorageCell, StorageZone, Warehouse

from .models import StockBalance, StockDocument, StockMovement


class StockAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = get_user_model().objects.create_superuser(
            username="stock_admin",
            email="stock_admin@example.com",
            password="test-password-123",
        )
        cls.unit = Unit.objects.create(code="шт", name="Штука")
        cls.coffee = Product.objects.create(
            name="Кофе в зёрнах",
            sku="COF-001",
            unit=cls.unit,
        )
        cls.sugar = Product.objects.create(
            name="Сахар-песок",
            sku="SUG-001",
            unit=cls.unit,
        )
        cls.supplier = Counterparty.objects.create(
            code="SUP-001",
            name="ООО «Поставщик»",
            kind=Counterparty.Kind.SUPPLIER,
        )
        cls.customer = Counterparty.objects.create(
            code="CUS-001",
            name="ООО «Получатель»",
            kind=Counterparty.Kind.CUSTOMER,
        )
        cls.main = Warehouse.objects.create(code="WH-01", name="Основной склад")
        cls.reserve = Warehouse.objects.create(code="WH-02", name="Резервный склад")
        cls.zone = StorageZone.objects.create(warehouse=cls.main, code="A", name="Зона A")
        cls.reserve_zone = StorageZone.objects.create(
            warehouse=cls.reserve, code="C", name="Зона C"
        )
        cls.cell_a1 = StorageCell.objects.create(zone=cls.zone, code="A-01-01")
        cls.cell_a2 = StorageCell.objects.create(zone=cls.zone, code="A-01-02")
        cls.reserve_cell = StorageCell.objects.create(
            zone=cls.reserve_zone, code="C-01-01"
        )

    def setUp(self):
        self.client.force_authenticate(self.admin_user)

    def receipt_payload(self, quantity="10.000", cell=None):
        return {
            "doc_type": "receipt",
            "warehouse": self.main.pk,
            "counterparty": self.supplier.pk,
            "lines": [
                {
                    "product": self.coffee.pk,
                    "quantity": quantity,
                    "to_cell": (cell or self.cell_a1).pk,
                }
            ],
        }

    def create_receipt(self, quantity="10.000"):
        return self.client.post(
            "/api/v1/documents/", self.receipt_payload(quantity), format="json"
        )

    def test_create_post_and_unpost_receipt_via_api(self):
        create_response = self.create_receipt()

        self.assertEqual(create_response.status_code, 201)
        created = create_response.json()
        self.assertEqual(created["status"], "draft")
        self.assertEqual(created["status_display"], "Черновик")
        self.assertEqual(created["doc_type_display"], "Приход")
        self.assertTrue(created["number"].startswith("ПРИХ-"))
        self.assertEqual(created["warehouse"]["code"], "WH-01")
        self.assertEqual(created["counterparty"]["code"], "SUP-001")
        self.assertEqual(created["lines"][0]["product"]["sku"], "COF-001")
        self.assertEqual(created["lines"][0]["to_cell"]["code"], "A-01-01")
        self.assertEqual(Decimal(created["lines"][0]["quantity"]), Decimal("10"))
        self.assertIsNone(created["lines"][0]["expected_quantity"])
        self.assertFalse(StockMovement.objects.exists())
        self.assertFalse(StockBalance.objects.exists())

        document_id = created["id"]
        post_response = self.client.post(
            f"/api/v1/documents/{document_id}/post/", {}, format="json"
        )
        self.assertEqual(post_response.status_code, 200)
        posted = post_response.json()
        self.assertEqual(posted["status"], "posted")
        self.assertEqual(posted["status_display"], "Проведён")
        self.assertIsNotNone(posted["posted_at"])

        balance_response = self.client.get("/api/v1/balances/")
        self.assertEqual(balance_response.status_code, 200)
        balances = balance_response.json()
        self.assertEqual(len(balances), 1)
        self.assertEqual(balances[0]["product"]["sku"], "COF-001")
        self.assertEqual(balances[0]["cell"]["code"], "A-01-01")
        self.assertEqual(balances[0]["cell"]["zone"]["name"], "Зона A")
        self.assertEqual(balances[0]["cell"]["warehouse"]["code"], "WH-01")
        self.assertEqual(Decimal(balances[0]["quantity"]), Decimal("10"))

        movement_response = self.client.get("/api/v1/movements/")
        self.assertEqual(movement_response.status_code, 200)
        movements = movement_response.json()
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0]["document"]["number"], created["number"])
        self.assertEqual(Decimal(movements[0]["quantity_delta"]), Decimal("10"))
        self.assertEqual(movements[0]["product"]["sku"], "COF-001")

        unpost_response = self.client.post(
            f"/api/v1/documents/{document_id}/unpost/", {}, format="json"
        )
        self.assertEqual(unpost_response.status_code, 200)
        self.assertEqual(unpost_response.json()["status"], "draft")
        self.assertIsNone(unpost_response.json()["posted_at"])
        self.assertFalse(StockMovement.objects.exists())
        self.assertEqual(StockBalance.objects.get().quantity, Decimal("0"))

    def test_document_create_rejects_invalid_payloads(self):
        no_lines = self.client.post(
            "/api/v1/documents/",
            {"doc_type": "receipt", "warehouse": self.main.pk, "lines": []},
            format="json",
        )
        wrong_warehouse = self.client.post(
            "/api/v1/documents/",
            self.receipt_payload(cell=self.reserve_cell),
            format="json",
        )
        wrong_counterparty = self.client.post(
            "/api/v1/documents/",
            {
                "doc_type": "receipt",
                "warehouse": self.main.pk,
                "counterparty": self.customer.pk,
                "lines": [
                    {
                        "product": self.coffee.pk,
                        "quantity": "1",
                        "to_cell": self.cell_a1.pk,
                    }
                ],
            },
            format="json",
        )
        zero_quantity = self.create_receipt(quantity="0")

        self.assertEqual(no_lines.status_code, 400)
        self.assertIn("lines", no_lines.json())
        self.assertEqual(wrong_warehouse.status_code, 400)
        self.assertIn("lines", wrong_warehouse.json())
        self.assertEqual(wrong_counterparty.status_code, 400)
        self.assertIn("counterparty", wrong_counterparty.json())
        self.assertEqual(zero_quantity.status_code, 400)
        self.assertIn("lines", zero_quantity.json())
        self.assertFalse(StockDocument.objects.exists())

    def test_issue_with_insufficient_stock_returns_400_and_stays_draft(self):
        receipt = self.create_receipt(quantity="3").json()
        self.client.post(
            f"/api/v1/documents/{receipt['id']}/post/", {}, format="json"
        )
        issue = self.client.post(
            "/api/v1/documents/",
            {
                "doc_type": "issue",
                "warehouse": self.main.pk,
                "counterparty": self.customer.pk,
                "lines": [
                    {
                        "product": self.coffee.pk,
                        "quantity": "5",
                        "from_cell": self.cell_a1.pk,
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(issue.status_code, 201)

        response = self.client.post(
            f"/api/v1/documents/{issue.json()['id']}/post/", {}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Недостаточно товара", str(response.json()))
        issue_document = StockDocument.objects.get(pk=issue.json()["id"])
        self.assertEqual(issue_document.status, StockDocument.Status.DRAFT)
        self.assertEqual(
            StockBalance.objects.get(product=self.coffee, cell=self.cell_a1).quantity,
            Decimal("3"),
        )

    def test_inventory_via_api_returns_discrepancy_and_adjusts_stock(self):
        receipt = self.create_receipt(quantity="10").json()
        self.client.post(
            f"/api/v1/documents/{receipt['id']}/post/", {}, format="json"
        )
        inventory = self.client.post(
            "/api/v1/documents/",
            {
                "doc_type": "inventory",
                "warehouse": self.main.pk,
                "lines": [
                    {
                        "product": self.coffee.pk,
                        "quantity": "7",
                        "cell": self.cell_a1.pk,
                    },
                    {
                        "product": self.sugar.pk,
                        "quantity": "2",
                        "cell": self.cell_a2.pk,
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(inventory.status_code, 201)
        document_id = inventory.json()["id"]

        response = self.client.post(
            f"/api/v1/documents/{document_id}/post/", {}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        lines = response.json()["lines"]
        self.assertEqual(Decimal(lines[0]["expected_quantity"]), Decimal("10"))
        self.assertEqual(Decimal(lines[0]["discrepancy"]), Decimal("-3"))
        self.assertEqual(Decimal(lines[1]["expected_quantity"]), Decimal("0"))
        self.assertEqual(Decimal(lines[1]["discrepancy"]), Decimal("2"))
        self.assertEqual(
            StockBalance.objects.get(product=self.coffee, cell=self.cell_a1).quantity,
            Decimal("7"),
        )
        self.assertEqual(
            StockBalance.objects.get(product=self.sugar, cell=self.cell_a2).quantity,
            Decimal("2"),
        )

    def test_document_filters_and_delete_rules(self):
        draft = self.create_receipt().json()
        posted = self.create_receipt(quantity="2").json()
        self.client.post(
            f"/api/v1/documents/{posted['id']}/post/", {}, format="json"
        )

        drafts = self.client.get("/api/v1/documents/?status=draft").json()
        receipts = self.client.get("/api/v1/documents/?doc_type=receipt").json()
        self.assertEqual([item["id"] for item in drafts], [draft["id"]])
        self.assertEqual({item["id"] for item in receipts}, {draft["id"], posted["id"]})

        posted_delete = self.client.delete(f"/api/v1/documents/{posted['id']}/")
        draft_delete = self.client.delete(f"/api/v1/documents/{draft['id']}/")
        self.assertEqual(posted_delete.status_code, 400)
        self.assertEqual(draft_delete.status_code, 204)
        self.assertTrue(StockDocument.objects.filter(pk=posted["id"]).exists())
        self.assertFalse(StockDocument.objects.filter(pk=draft["id"]).exists())

    def test_balance_and_movement_filters(self):
        first = self.create_receipt(quantity="10").json()
        self.client.post(f"/api/v1/documents/{first['id']}/post/", {}, format="json")
        second = self.client.post(
            "/api/v1/documents/",
            {
                "doc_type": "receipt",
                "warehouse": self.main.pk,
                "lines": [
                    {
                        "product": self.coffee.pk,
                        "quantity": "4",
                        "to_cell": self.cell_a2.pk,
                    }
                ],
            },
            format="json",
        ).json()
        self.client.post(f"/api/v1/documents/{second['id']}/post/", {}, format="json")

        only_cell = self.client.get(f"/api/v1/balances/?cell={self.cell_a2.pk}").json()
        in_stock = self.client.get("/api/v1/balances/?in_stock=true").json()
        wrong_warehouse = self.client.get(
            f"/api/v1/balances/?warehouse={self.reserve.pk}"
        ).json()
        self.assertEqual(len(only_cell), 1)
        self.assertEqual(only_cell[0]["cell"]["code"], "A-01-02")
        self.assertEqual(len(in_stock), 2)
        self.assertEqual(wrong_warehouse, [])

        movements = self.client.get(
            f"/api/v1/movements/?document={second['id']}"
        ).json()
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0]["cell"]["code"], "A-01-02")
        self.assertEqual(Decimal(movements[0]["quantity_delta"]), Decimal("4"))

    def test_read_only_collections_reject_writes(self):
        self.assertEqual(
            self.client.post("/api/v1/balances/", {}, format="json").status_code, 405
        )
        self.assertEqual(
            self.client.post("/api/v1/movements/", {}, format="json").status_code, 405
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/counterparties/",
                {"code": "X", "name": "X"},
                format="json",
            ).status_code,
            405,
        )

    def test_invalid_numeric_filters_return_400(self):
        for url in (
            "/api/v1/balances/?warehouse=abc",
            "/api/v1/movements/?document=abc",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 400)
