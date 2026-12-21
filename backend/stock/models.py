from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone

from catalog.models import Counterparty, Product
from warehouse.models import StorageCell, Warehouse


class StockDocument(models.Model):
    """Складской документ: приход, расход, перемещение или инвентаризация."""

    class DocumentType(models.TextChoices):
        RECEIPT = "receipt", "Приход"
        ISSUE = "issue", "Расход"
        TRANSFER = "transfer", "Перемещение"
        INVENTORY = "inventory", "Инвентаризация"

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        POSTED = "posted", "Проведён"

    NUMBER_PREFIXES = {
        DocumentType.RECEIPT: "ПРИХ",
        DocumentType.ISSUE: "ОТГР",
        DocumentType.TRANSFER: "ПЕРМ",
        DocumentType.INVENTORY: "ИНВ",
    }

    number = models.CharField(
        "Номер",
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    doc_type = models.CharField("Тип документа", max_length=16, choices=DocumentType.choices)
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    document_date = models.DateTimeField("Дата документа", default=timezone.now)
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="stock_documents",
        verbose_name="Склад",
    )
    destination_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="destination_documents",
        verbose_name="Склад-получатель (перемещение)",
    )
    counterparty = models.ForeignKey(
        Counterparty,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_documents",
        verbose_name="Контрагент",
    )
    note = models.TextField("Комментарий", blank=True)
    posted_at = models.DateTimeField("Проведён", null=True, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлён", auto_now=True)

    class Meta:
        ordering = ["-document_date", "-id"]
        verbose_name = "Складской документ"
        verbose_name_plural = "Складские документы"

    def __str__(self) -> str:
        return f"{self.number or 'Новый документ'} — {self.get_doc_type_display()}"

    def save(self, *args, **kwargs):
        if self.number:
            return super().save(*args, **kwargs)
        super().save(*args, **kwargs)
        prefix = self.NUMBER_PREFIXES[self.doc_type]
        self.number = f"{prefix}-{self.pk:06d}"
        super().save(update_fields=["number"])


class StockDocumentLine(models.Model):
    """Строка складского документа."""

    document = models.ForeignKey(
        StockDocument,
        on_delete=models.CASCADE,
        related_name="lines",
        verbose_name="Документ",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="document_lines",
        verbose_name="Товар",
    )
    quantity = models.DecimalField("Количество", max_digits=14, decimal_places=3)
    from_cell = models.ForeignKey(
        StorageCell,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="outbound_lines",
        verbose_name="Ячейка-источник",
    )
    to_cell = models.ForeignKey(
        StorageCell,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inbound_lines",
        verbose_name="Ячейка-получатель",
    )
    cell = models.ForeignKey(
        StorageCell,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inventory_lines",
        verbose_name="Ячейка инвентаризации",
    )
    expected_quantity = models.DecimalField(
        "Учётный остаток",
        max_digits=14,
        decimal_places=3,
        null=True,
        blank=True,
        editable=False,
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "Строка документа"
        verbose_name_plural = "Строки документов"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="stock_line_quantity_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.document}: {self.product} × {self.quantity}"

    @property
    def discrepancy(self):
        """Расхождение по инвентаризации: факт минус учётный остаток."""
        if self.expected_quantity is None:
            return None
        return self.quantity - self.expected_quantity


class StockBalance(models.Model):
    """Текущий остаток товара в адресной ячейке."""

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="balances",
        verbose_name="Товар",
    )
    cell = models.ForeignKey(
        StorageCell,
        on_delete=models.PROTECT,
        related_name="balances",
        verbose_name="Ячейка",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=14,
        decimal_places=3,
        default=Decimal("0"),
    )
    updated_at = models.DateTimeField("Обновлён", auto_now=True)

    class Meta:
        ordering = ["cell_id", "product_id"]
        verbose_name = "Остаток товара"
        verbose_name_plural = "Остатки товаров"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "cell"],
                name="uniq_stock_balance_product_cell",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="stock_balance_quantity_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product.sku} @ {self.cell.code}: {self.quantity}"


class StockMovement(models.Model):
    """Запись журнала движения товара по ячейке."""

    document = models.ForeignKey(
        StockDocument,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="Документ",
    )
    line = models.ForeignKey(
        StockDocumentLine,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="Строка документа",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="stock_movements",
        verbose_name="Товар",
    )
    cell = models.ForeignKey(
        StorageCell,
        on_delete=models.PROTECT,
        related_name="stock_movements",
        verbose_name="Ячейка",
    )
    quantity_delta = models.DecimalField(
        "Изменение количества",
        max_digits=14,
        decimal_places=3,
    )
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Движение товара"
        verbose_name_plural = "Движения товаров"
        constraints = [
            models.CheckConstraint(
                condition=~Q(quantity_delta=0),
                name="stock_movement_delta_not_zero",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.document.number}: {self.product.sku} @ {self.cell.code} {self.quantity_delta:+}"
