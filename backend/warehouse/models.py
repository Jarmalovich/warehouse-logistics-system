from django.db import models


class Warehouse(models.Model):
    """Склад — верхний уровень адресного хранения."""

    code = models.CharField("Код", max_length=32, unique=True)
    name = models.CharField("Название", max_length=255)

    class Meta:
        ordering = ["code"]
        verbose_name = "Склад"
        verbose_name_plural = "Склады"

    def __str__(self) -> str:
        return f"{self.code} — {self.name}"


class StorageZone(models.Model):
    """Зона хранения внутри склада."""

    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="zones",
        verbose_name="Склад",
    )
    code = models.CharField("Код", max_length=32)
    name = models.CharField("Название", max_length=255)

    class Meta:
        ordering = ["warehouse_id", "code"]
        verbose_name = "Зона хранения"
        verbose_name_plural = "Зоны хранения"
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "code"],
                name="uniq_storage_zone_code_per_warehouse",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.warehouse.code} / {self.code} — {self.name}"


class StorageCell(models.Model):
    """Адресная ячейка внутри зоны хранения."""

    zone = models.ForeignKey(
        StorageZone,
        on_delete=models.CASCADE,
        related_name="cells",
        verbose_name="Зона хранения",
    )
    code = models.CharField("Код", max_length=32)

    class Meta:
        ordering = ["zone_id", "code"]
        verbose_name = "Адресная ячейка"
        verbose_name_plural = "Адресные ячейки"
        constraints = [
            models.UniqueConstraint(
                fields=["zone", "code"],
                name="uniq_storage_cell_code_per_zone",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.zone.warehouse.code} / {self.zone.code} / {self.code}"
