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
