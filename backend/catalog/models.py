from django.db import models


class Unit(models.Model):
    """Единица измерения из справочника."""

    code = models.CharField("Код", max_length=16, unique=True)
    name = models.CharField("Наименование", max_length=100)

    class Meta:
        ordering = ["name"]
        verbose_name = "Единица измерения"
        verbose_name_plural = "Единицы измерения"

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class Product(models.Model):
    """Позиция номенклатуры."""

    name = models.CharField("Наименование", max_length=255)
    sku = models.CharField("Артикул", max_length=64, unique=True)
    unit = models.ForeignKey(
        Unit,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="Единица измерения",
    )
    description = models.TextField("Описание", blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Позиция номенклатуры"
        verbose_name_plural = "Номенклатура"

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"


class ProductAttribute(models.Model):
    """Дополнительная характеристика товара (например, сорт или материал)."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="attributes",
        verbose_name="Товар",
    )
    name = models.CharField("Характеристика", max_length=100)
    value = models.CharField("Значение", max_length=255)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "name"],
                name="uniq_product_attribute_name",
            ),
        ]
        verbose_name = "Характеристика товара"
        verbose_name_plural = "Характеристики товара"

    def __str__(self) -> str:
        return f"{self.name}: {self.value}"


class Barcode(models.Model):
    """Штрихкод, привязанный к позиции номенклатуры."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="barcodes",
        verbose_name="Товар",
    )
    code = models.CharField("Штрихкод", max_length=64, unique=True)

    class Meta:
        ordering = ["code"]
        verbose_name = "Штрихкод"
        verbose_name_plural = "Штрихкоды"

    def __str__(self) -> str:
        return self.code


class Counterparty(models.Model):
    """Контрагент: поставщик, получатель или и то и другое."""

    class Kind(models.TextChoices):
        SUPPLIER = "supplier", "Поставщик"
        CUSTOMER = "customer", "Получатель"
        BOTH = "both", "Поставщик и получатель"

    code = models.CharField("Код", max_length=32, unique=True)
    name = models.CharField("Наименование", max_length=255)
    kind = models.CharField(
        "Тип",
        max_length=16,
        choices=Kind.choices,
        default=Kind.SUPPLIER,
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "Контрагент"
        verbose_name_plural = "Контрагенты"

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"
